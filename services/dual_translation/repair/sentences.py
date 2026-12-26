"""Sentence model for guided repair (tech 3.1).

``build_sentence_pairs(gold_l2, reproduction)`` is the pairing the single-call
grader numbered, so ``dt_error_instance.sentence_index`` indexes it. Only offsets
are kept; sentences are re-sliced from ``dt_submission.reproduction`` and
``dt_passage.l2_text`` whenever they are needed.

Pure except ``l1_prompts(db, ...)``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

from services.dual_translation.passage_builder import join_sentences
from services.dual_translation.sentence_pairs import build_sentence_pairs, split_sentences

logger = logging.getLogger(__name__)

_USABLE_VERDICTS = ("pass", "rewritten")


@dataclass(frozen=True)
class PairModel:
    index: int
    repro_start: int
    repro_end: int
    ref_start: int
    ref_end: int
    # Raw (unstripped) pair bounds, used to place merged reference sentences.
    raw_ref_start: int
    raw_ref_end: int


def stripped(text: str, start: int, end: int) -> tuple[int, int]:
    """[start, end) moved inward past leading/trailing whitespace (may be empty)."""
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def sentence_model(gold_l2: str, reproduction: str) -> list[PairModel]:
    """One PairModel per sentence pair, with stripped offsets."""
    pairs = build_sentence_pairs(gold_l2 or "", reproduction or "").pairs
    out = []
    for i, pair in enumerate(pairs):
        rs, re_ = stripped(reproduction or "", pair.repro.start, pair.repro.end)
        fs, fe = stripped(gold_l2 or "", pair.ref.start, pair.ref.end)
        out.append(PairModel(i, rs, re_, fs, fe, pair.ref.start, pair.ref.end))
    return out


def local_span(span, start: int, end: int) -> Optional[tuple[int, int]]:
    """An absolute [s, e] span -> local offsets inside [start, end), clamped to the
    sentence. None when the span is unusable or does not lie inside the sentence
    after clamping (then it is not locatable)."""
    if not isinstance(span, (list, tuple)) or len(span) != 2:
        return None
    try:
        s, e = int(span[0]), int(span[1])
    except (TypeError, ValueError):
        return None
    if e < s:
        return None
    length = end - start
    ls, le = s - start, e - start
    if le < 0 or ls > length:
        return None  # wholly outside the sentence
    ls, le = max(0, min(ls, length)), max(0, min(le, length))
    return ls, le


def l1_prompts(db, *, passage: dict, gold_l2: str, l1_language_id: int, l1_code: str,
               model: list[PairModel], l1_passage_text: Optional[str]) -> list[Optional[str]]:
    """The L1 prompt sentence for each pair, or None (tech 3.1 rules 1-3)."""
    return l1_context(db, passage=passage, gold_l2=gold_l2, l1_language_id=l1_language_id,
                      l1_code=l1_code, model=model, l1_passage_text=l1_passage_text)[0]


def l1_context(db, *, passage: dict, gold_l2: str, l1_language_id: int, l1_code: str,
               model: list[PairModel], l1_passage_text: Optional[str], loaded: Optional[dict] = None):
    """-> (per-pair L1 prompts, whole L1 passage text or None). The whole text is
    ``l1_passage_text`` when the caller has one, else the joined sentence-window
    references (the normal case: every passage is a sentence window). ``loaded``: the
    ``load_l1_texts`` result of a caller that read many windows at once."""
    gold_sentences = split_sentences(gold_l2 or "")
    l1_texts: Optional[list[str]] = None
    range_texts: Optional[list[str]] = None
    window = window_of(passage, l1_language_id)
    if window is not None:
        try:
            l1_texts = (load_l1_texts(db, [window]) if loaded is None else loaded).get(window)
        except Exception as exc:  # noqa: BLE001 - prompts are optional; rule 2/3 still apply
            logger.warning("dt_repair: range-passage L1 lookup failed: %s", exc)
            l1_texts = None
        range_texts = l1_texts
        if l1_texts is not None and len(l1_texts) != len(gold_sentences):
            l1_texts = None
    if l1_texts is None and l1_passage_text:
        split = [s.text.strip() for s in split_sentences(l1_passage_text)]
        if len(split) == len(gold_sentences):
            l1_texts = split
    whole = l1_passage_text or (join_sentences(range_texts, l1_code) if range_texts else None)
    if l1_texts is None:
        return [None] * len(model), whole
    return positional_prompts(gold_sentences, l1_texts, model, l1_code), whole


def positional_prompts(gold_sentences, l1_texts: list, model: list[PairModel],
                       l1_code: str) -> list[Optional[str]]:
    """Join the L1 texts of every gold sentence lying inside each pair's raw
    reference span (handles merged pairs)."""
    out: list[Optional[str]] = []
    for pm in model:
        parts = [l1_texts[i] for i, s in enumerate(gold_sentences)
                 if s.start >= pm.raw_ref_start and s.end <= pm.raw_ref_end and l1_texts[i]]
        out.append(join_sentences(parts, l1_code) if parts else None)
    return out


def window_of(passage: dict, l1_language_id: int) -> Optional[tuple]:
    """(test_id, first idx, last idx, l1) of a sentence-window passage, else None."""
    start, end, test_id = (passage.get(k) for k in ("sentence_start", "sentence_end", "source_ref_id"))
    if start is None or end is None or not test_id:
        return None
    return str(test_id), int(start), int(end), l1_language_id


def load_l1_texts(db, windows) -> dict:
    """{window: its usable L1 reference texts in idx order, or None when any sentence
    lacks one}. Two queries per L1, however many windows are asked for. Same rule as
    routes/dual_translation._get_usable_references (copied, not imported: services
    must not import route modules)."""
    out: dict = {}
    by_l1: dict = {}
    for window in windows:
        if window is not None:
            by_l1.setdefault(window[3], set()).add(window)
    for l1_language_id, wanted in by_l1.items():
        rows = (
            db.table("test_sentences").select("id, test_id, idx")
            .in_("test_id", sorted({w[0] for w in wanted}))
            .gte("idx", min(w[1] for w in wanted)).lte("idx", max(w[2] for w in wanted))
            .order("idx").execute()
        ).data or []
        ids = {w: [r["id"] for r in rows if str(r["test_id"]) == w[0] and w[1] <= r["idx"] <= w[2]]
               for w in wanted}
        needed = sorted({i for sentence_ids in ids.values() for i in sentence_ids})
        refs = (
            db.table("test_sentence_references")
            .select("sentence_id, l1_text, review_verdict")
            .in_("sentence_id", needed)
            .eq("l1_language_id", l1_language_id)
            .eq("is_active", True)
            .in_("review_verdict", list(_USABLE_VERDICTS))
            .execute()
        ).data or [] if needed else []
        text_of = {r["sentence_id"]: (r.get("l1_text") or "").strip() for r in refs
                   if r.get("review_verdict") in _USABLE_VERDICTS}
        for window, sentence_ids in ids.items():
            texts = [text_of.get(i) for i in sentence_ids]
            out[window] = texts if texts and all(texts) else None
    return out


def shown_passage_text(db, passage: dict, l1_language_id: int, l1_code: str) -> Optional[str]:
    """The passage as the learner was shown it, in their own language; None when it
    cannot be read (grading then goes on without it)."""
    window = window_of(passage, l1_language_id)
    if window is None:
        return None
    try:
        texts = load_l1_texts(db, [window]).get(window)
    except Exception as exc:  # noqa: BLE001 - never blocks grading
        logger.warning("dual_translation: L1 passage lookup failed: %s", exc)
        return None
    return join_sentences(texts, l1_code) if texts else None
