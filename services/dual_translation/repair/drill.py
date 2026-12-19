"""Lock-in drill planning after "Show answer" (tech 18.1a, 18.3). Pure.

No database, no model, no I/O, no module state: everything the functions need is
passed in (the severity weights come from the grading rubric, read by the caller;
nothing numeric about severities lives here). All offsets are code-point offsets
into the sentence given (Python ``str`` indexes), never UTF-16.

* ``plan_rounds`` - the random-gap rounds of phase 2, seeded so a reload shows the
  same gaps.
* ``sentence_penalty`` / ``is_low_graded`` - the "low grade on a sentence" rule that
  lets a ``direct`` answer trigger the drill (18.1a).
"""

from __future__ import annotations

import logging
import math
import random
import unicodedata
from typing import Iterable, Optional, Sequence

logger = logging.getLogger(__name__)

MAX_ROUNDS = 3
RETRY_RESAMPLES = 5                      # 18.3 step 4
DEFAULT_SHARES = (0.3, 0.5, 0.7)         # DT_REPAIR_DRILL_GAP_SHARES default; the caller passes the setting
DEFAULT_CONFIDENCE = 0.5                 # an error without a confidence counts, as in planner._confidence
_JOINERS = frozenset("'’ʼ-‐‑")   # apostrophes and hyphens inside a word (en / es)


# ---------------------------------------------------------------------------
# Units
# ---------------------------------------------------------------------------

def _is_mark(ch: str) -> bool:
    return unicodedata.category(ch).startswith("M")


def _lang(l2_code: Optional[str]) -> str:
    code = (l2_code or "").lower()
    if code.startswith("zh"):
        return "zh"
    if code.startswith("ja"):
        return "ja"
    return "latin"


def _latin_units(text: str) -> list:
    """English / Spanish: maximal runs of letters, digits, apostrophes and hyphens
    (combining marks stay with their letter); edge joiners are trimmed; a run with no
    letter or digit is not a unit."""
    out: list = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if not (ch.isalnum() or ch in _JOINERS or _is_mark(ch)):
            i += 1
            continue
        j = i
        while j < n and (text[j].isalnum() or text[j] in _JOINERS or _is_mark(text[j])):
            j += 1
        s, e = i, j
        while s < e and (text[s] in _JOINERS or _is_mark(text[s])):
            s += 1
        while e > s and text[e - 1] in _JOINERS:
            e -= 1
        if any(c.isalnum() for c in text[s:e]):
            out.append((s, e))
        i = j
    return out


def _char_units(text: str) -> list:
    """One unit per non-punctuation character (Japanese; Chinese without jieba). A
    combining mark (kana voicing mark, accent) belongs to the character before it."""
    out: list = []
    for i, ch in enumerate(text):
        if ch.isalnum():
            out.append((i, i + 1))
        elif _is_mark(ch) and out and out[-1][1] == i:
            out[-1] = (out[-1][0], i + 1)
    return out


def _load_jieba():
    """The Chinese segmenter ``services/dictation/tokenizer.py`` uses; None when it is
    not installed (the caller then falls back to one unit per character). Tests patch
    this."""
    try:
        import jieba
        return jieba
    except ImportError:
        logger.warning("jieba not installed; Chinese drill gaps fall back to one character each")
        return None


def _zh_units(text: str) -> list:
    jieba = _load_jieba()
    if jieba is None:
        return _char_units(text)
    try:
        tokens = list(jieba.tokenize(text))
    except Exception as exc:  # noqa: BLE001 - a segmenter fault must not break the reveal
        logger.warning("jieba could not segment the drill sentence (%s); using characters", exc)
        return _char_units(text)
    out: list = []
    for _word, s, e in tokens:
        while s < e and not text[s].isalnum():
            s += 1
        while e > s and not (text[e - 1].isalnum() or _is_mark(text[e - 1])):
            e -= 1
        if s < e and any(c.isalnum() for c in text[s:e]):
            out.append((s, e))
    return out


def units(sentence: str, l2_code: Optional[str]) -> list:
    """Word-like units of ``sentence`` as ``(start, end)`` code-point spans, in order.
    Punctuation and whitespace are never units."""
    text = sentence or ""
    lang = _lang(l2_code)
    if lang == "zh":
        return _zh_units(text)
    if lang == "ja":
        return _char_units(text)
    return _latin_units(text)


# ---------------------------------------------------------------------------
# Rounds
# ---------------------------------------------------------------------------

def _clean_marks(marks) -> list:
    out = []
    for m in marks or ():
        if isinstance(m, (list, tuple)) and len(m) == 2 and all(isinstance(v, int) and not isinstance(v, bool) for v in m):
            out.append((m[0], m[1]))
    return out


def _overlaps(unit: tuple, mark: tuple) -> bool:
    us, ue = unit
    ms, me = mark
    if ms == me:  # a zero-width mark sits inside the unit
        return us <= ms < ue
    return us < me and ms < ue


def blank_count(share: float, n: int) -> int:
    """``k = clamp(floor(share * n + 0.5), 1, max(1, n - 1))`` (18.3 step 2)."""
    return max(1, min(max(1, n - 1), math.floor(share * n + 0.5)))


def _choose(spans: list, marks: list, k: int, rng: random.Random) -> list:
    """Indices of the blanked units: one that overlaps a mark first (when marks exist and
    some unit overlaps one), then ``k - 1`` more uniformly from the rest."""
    chosen: list = []
    marked = [i for i, u in enumerate(spans) if any(_overlaps(u, m) for m in marks)]
    if marked:
        chosen.append(rng.choice(marked))
    rest = [i for i in range(len(spans)) if i not in chosen]
    chosen.extend(rng.sample(rest, min(max(0, k - len(chosen)), len(rest))))
    return sorted(chosen)


def _gaps(sentence: str, spans: list, chosen: Sequence[int]) -> list:
    """Chosen units as sorted ``[start, end]`` gaps; units with only whitespace between
    them (or adjacent) merge into one gap."""
    gaps: list = []
    for i in chosen:
        s, e = spans[i]
        if gaps and sentence[gaps[-1][1]:s].strip() == "":
            gaps[-1][1] = e
        else:
            gaps.append([s, e])
    return gaps


def plan_rounds(answer_sentence: str, answer_marks, l2_code: Optional[str], item_id, sitting,
                shares: Optional[Iterable[float]] = None) -> list:
    """The gap rounds of the drill's phase 2 (18.3).

    Returns ``[{"share", "gaps", "retry_gaps"}, ...]`` (1-3 entries; ``[]`` when the
    sentence has no unit). ``rounds = min(3, max(1, n - 1))`` for ``n`` units, with the
    first ``rounds`` of ``shares`` (default ``0.3, 0.5, 0.7``; fewer shares than rounds
    means fewer rounds). Round ``r`` (1-based) uses
    ``random.Random(f"{item_id}:{sitting}:{r}:{attempt}")``: attempt 0 gives ``gaps``,
    attempt 1 gives ``retry_gaps`` (drawn again up to 5 times until it differs from
    ``gaps``, then accepted whatever it is). The same arguments always give the same
    result; the global random generator is never used."""
    sentence = answer_sentence or ""
    spans = units(sentence, l2_code)
    n = len(spans)
    if n == 0:
        return []
    share_list = [float(s) for s in (shares if shares is not None else DEFAULT_SHARES)] or list(DEFAULT_SHARES)
    rounds = min(MAX_ROUNDS, max(1, n - 1), len(share_list))
    marks = _clean_marks(answer_marks)
    out = []
    for r in range(1, rounds + 1):
        share = share_list[r - 1]
        k = blank_count(share, n)
        gaps = _gaps(sentence, spans, _choose(spans, marks, k, random.Random(f"{item_id}:{sitting}:{r}:0")))
        rng = random.Random(f"{item_id}:{sitting}:{r}:1")
        retry = _gaps(sentence, spans, _choose(spans, marks, k, rng))
        for _ in range(RETRY_RESAMPLES):
            if retry != gaps:
                break
            retry = _gaps(sentence, spans, _choose(spans, marks, k, rng))
        out.append({"share": share, "gaps": gaps, "retry_gaps": retry})
    return out


# ---------------------------------------------------------------------------
# Low grade on a sentence (18.1a)
# ---------------------------------------------------------------------------

def _confidence(err: dict) -> float:
    try:
        value = err.get("confidence")
        return float(value if value is not None else DEFAULT_CONFIDENCE)
    except (TypeError, ValueError):
        return DEFAULT_CONFIDENCE


def sentence_penalty(errors: Iterable[dict], weights: dict, min_confidence: float) -> float:
    """``Σ weights[severity]`` over the errors whose confidence is at least
    ``min_confidence``. ``weights`` is the rubric's ``severity_weights`` (passed in); a
    severity it does not list adds nothing."""
    total = 0.0
    for err in errors or ():
        if _confidence(err) < min_confidence:
            continue
        w = (weights or {}).get(err.get("severity"))
        if isinstance(w, (int, float)) and not isinstance(w, bool):
            total += w
    return total


def is_low_graded(errors: Iterable[dict], weights: dict, min_confidence: float, threshold: float) -> bool:
    """A sentence is low-graded when its penalty is at least ``threshold``."""
    return sentence_penalty(errors, weights, min_confidence) >= threshold
