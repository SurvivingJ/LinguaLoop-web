"""Error-profile page content: plain-language names and the per-type detail view.

The profile list (``GET /api/dual-translation/profile``) gets a plain title and a
one-line meaning for each mistake type from ``profile_content/explainers.json``.
Tapping a type calls ``GET /api/dual-translation/profile/<l2>/<subtype>``, built
here from what is already stored, with no new tables:

* ``mistakes`` - the learner's own recent mistakes of that type: their sentence
  with the wrong part marked, and the same sentence corrected (only the flagged
  part changed) or, when the correction is the whole sentence, the model sentence;
  identical mistakes are merged and counted;
* ``words`` - for word-level types (wrong word, kanji, measure word ...), every
  distinct "you wrote X -> use Y" pair, because those are words to learn one by
  one rather than one pattern; wrong-word mistakes also carry their mistake ids and
  a ``group`` (``new`` word or ``mixed`` up, word_known.py) the learner can change;
* ``examples`` - written correct examples of the type in the study language
  (``profile_content/examples_<l2>.json``), glossed in the learner's language;
* ``from_your_tests`` - for word-level types, sentences from tests the learner
  has taken that use one of the corrected words, with their translation.

Reads: dt_submission, dt_passage, dt_error_instance, test_attempts,
test_sentences, test_sentence_references. Writes nothing (answers go through word_known).
"""

from __future__ import annotations

import json
import logging
import os
from typing import Optional

from services.dual_translation import word_known
from services.dual_translation.repair import sentences

logger = logging.getLogger(__name__)

CONTENT_DIR = os.path.join(os.path.dirname(__file__), "profile_content")
L1_CODES = ("en", "zh", "ja")          # languages the explanations are written in
L2_CODES = ("en", "zh", "ja")          # study languages with written examples

# Types that are really a list of separate words, not one pattern.
WORD_LEVEL = frozenset({"word_choice", "collocation", "kanji_choice", "measure_word", "counter",
                        "lexical_form", "phrasal_verb"})

MAX_MISTAKES = 3
MAX_WORDS = 12
MAX_TEST_SENTENCES = 3
MAX_TEST_WORDS = 5
MAX_SUBMISSIONS = 500
EXPLANATION_MAX = 240
_PAGE = 1000
_CHUNK = 200
# Characters that would break a PostgREST ilike filter value; such a word is not searched.
_UNSAFE_LIKE = set(',()%_*\\"')

_cache: dict = {}


# ---------------------------------------------------------------------------
# Written content
# ---------------------------------------------------------------------------

def _load(name: str) -> dict:
    if name not in _cache:
        try:
            with open(os.path.join(CONTENT_DIR, name), encoding="utf-8") as f:
                _cache[name] = json.load(f)
        except (OSError, ValueError) as exc:
            logger.warning("dt profile: %s unavailable: %s", name, exc)
            _cache[name] = {}
    return _cache[name]


def explainers() -> dict:
    return _load("explainers.json").get("subtypes") or {}


def examples_for(l2_code: str) -> dict:
    if l2_code not in L2_CODES:
        return {}
    return _load(f"examples_{l2_code}.json").get("subtypes") or {}


def humanize(slug: str) -> str:
    return (slug or "").replace("_", " ").capitalize()


def explainer(subtype: str, l1_code: Optional[str]) -> dict:
    """``{title, what, tip, lang}`` in the learner's language, English when that
    language is not written; the bare type name when the type has no entry."""
    entry = explainers().get(subtype) or {}
    code = l1_code if l1_code in entry else "en"
    text = entry.get(code)
    if not text:
        return {"title": humanize(subtype), "what": None, "tip": None, "lang": "en"}
    return {"title": text.get("title"), "what": text.get("what"), "tip": text.get("tip"), "lang": code}


def _find_marks(text: str, mark) -> list:
    """Code-point ``[start, end]`` spans of each mark part in ``text`` (first occurrence)."""
    parts = mark if isinstance(mark, list) else [mark]
    out = []
    for part in parts:
        if not part:
            continue
        k = text.find(part)
        if k >= 0:
            out.append([k, k + len(part)])
    return sorted(out)


def correct_examples(subtype: str, l2_code: str, l1_code: Optional[str]) -> list:
    """The written correct examples of ``subtype`` in ``l2_code``, glossed in the
    learner's language (English when there is no gloss in it)."""
    out = []
    for ex in examples_for(l2_code).get(subtype) or []:
        text = ex.get("text") or ""
        if not text:
            continue
        gloss = ex.get("gloss") or {}
        lang = l1_code if l1_code in gloss else ("en" if "en" in gloss else next(iter(gloss), None))
        out.append({"text": text, "marks": _find_marks(text, ex.get("mark")), "not": ex.get("not"),
                    "gloss": gloss.get(lang) if lang else None, "gloss_lang": lang})
    return out


# ---------------------------------------------------------------------------
# The learner's own mistakes
# ---------------------------------------------------------------------------

def _pages(make_query, cap: Optional[int] = None) -> list:
    rows: list = []
    start = 0
    while True:
        page = make_query().range(start, start + _PAGE - 1).execute().data or []
        rows += page
        if len(page) < _PAGE or (cap is not None and len(rows) >= cap):
            return rows[:cap] if cap is not None else rows
        start += _PAGE


def _chunks(seq: list, n: int = _CHUNK):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def _norm(s) -> str:
    return " ".join(str(s or "").split()).casefold()


def _submissions(db, user_id: str, l2_language_id: int) -> tuple[dict, dict]:
    """``({submission_id: submission}, {passage_id: passage})`` of the learner's most
    recent submissions in this study language."""
    subs = _pages(lambda: (
        db.table("dt_submission").select("id, passage_id, reproduction, created_at")
        .eq("user_id", user_id).order("id", desc=True)
    ), cap=MAX_SUBMISSIONS)
    passage_ids = sorted({s["passage_id"] for s in subs if s.get("passage_id") is not None})
    passages: dict = {}
    for part in _chunks(passage_ids):
        rows = (db.table("dt_passage")
                .select("id, l2_language_id, l2_text, source_ref_id, sentence_start, sentence_end")
                .in_("id", part).execute()).data or []
        for p in rows:
            if p.get("l2_language_id") == l2_language_id:
                passages[p["id"]] = p
    by_id = {s["id"]: s for s in subs if s.get("passage_id") in passages and s.get("reproduction")}
    return by_id, passages


def _errors(db, submission_ids: list, subtype: str) -> list:
    rows: list = []
    for part in _chunks(submission_ids):
        rows += (db.table("dt_error_instance")
                 .select("id, submission_id, sentence_index, span_reproduction, span_reference, "
                         "learner_form, corrected_form, explanation, model_note, explanation_source, "
                         "span_source, correction_source, is_mistake, explanation_variant, created_at")
                 .in_("submission_id", part).eq("subtype", subtype).execute()).data or []
    # the profile leaves out slips the learner corrected themselves (synthesis.gate_mistakes)
    rows = [r for r in rows if not r.get("is_mistake")]
    rows.sort(key=lambda r: r["id"], reverse=True)
    return rows


def _mistake(err: dict, sub: dict, passage: dict) -> Optional[dict]:
    """One mistake as shown: the learner's sentence with the wrong part marked, and
    the corrected sentence with the fix marked."""
    repro = sub.get("reproduction") or ""
    gold = passage.get("l2_text") or ""
    model = sentences.sentence_model(gold, repro)
    idx = err.get("sentence_index")
    if not isinstance(idx, int) or not 0 <= idx < len(model):
        return None
    pair = model[idx]
    mine = repro[pair.repro_start:pair.repro_end]
    reference = gold[pair.ref_start:pair.ref_end]
    whole = err.get("correction_source") == "reference_sentence" or err.get("span_source") == "sentence"
    ls = None if whole else sentences.local_span(err.get("span_reproduction"), pair.repro_start, pair.repro_end)
    corrected = (err.get("corrected_form") or "").strip()
    if ls is not None and corrected:
        a, b = ls
        fixed = mine[:a] + corrected + mine[b:]
        fixed_marks = [[a, a + len(corrected)]]
        mine_marks = [[a, b]]
    else:
        fixed = reference
        rs = sentences.local_span(err.get("span_reference"), pair.ref_start, pair.ref_end)
        fixed_marks = [list(rs)] if rs and rs[1] > rs[0] and not whole else []
        mine_marks = [list(ls)] if ls else []
    if not fixed:
        return None
    if err.get("explanation_source") == "model" and err.get("model_note"):
        note = err["model_note"]
    else:
        note = err.get("explanation") or ""
    return {
        "learner_sentence": mine,
        "learner_marks": mine_marks,
        "corrected_sentence": fixed,
        "corrected_marks": fixed_marks,
        "learner_form": err.get("learner_form") or "",
        "corrected_form": corrected,
        "missing": not mine.strip(),
        "explanation": note[:EXPLANATION_MAX] if note else None,
        "at": err.get("created_at"),
        "times": 1,
        "_reference": reference,
        "_ids": [err["id"]],
        "_variant": err.get("explanation_variant"),
    }


def _merge(mistakes: list) -> list:
    """Identical mistakes (same wrong words, same correction) become one, counted."""
    out: dict = {}
    for m in mistakes:
        key = (_norm(m["learner_form"]), _norm(m["corrected_form"])) if m["learner_form"] or m["corrected_form"] \
            else (_norm(m["learner_sentence"]), _norm(m["corrected_sentence"]))
        if key in out:
            out[key]["times"] += 1
            out[key]["_ids"] += m["_ids"]
        else:
            out[key] = m
    return list(out.values())


# ---------------------------------------------------------------------------
# Sentences from the learner's tests
# ---------------------------------------------------------------------------

def _attempted_test_ids(db, user_id: str, l2_language_id: int) -> list:
    rows = _pages(lambda: (
        db.table("test_attempts").select("id, test_id, language_id")
        .eq("user_id", user_id).order("id", desc=True)
    ))
    seen, out = set(), []
    for r in rows:
        tid = r.get("test_id")
        if tid and tid not in seen and r.get("language_id") in (None, l2_language_id):
            seen.add(tid)
            out.append(tid)
    return out


def _test_sentences(db, user_id: str, l2_language_id: int, l1_language_id: int, words: list,
                    skip: set, l1_code: Optional[str] = None) -> list:
    """Up to MAX_TEST_SENTENCES sentences of the learner's tests that contain one of
    ``words`` (a corrected word), with their translation when there is one. Sentences
    in ``skip`` (the model sentences of the mistakes themselves) are left out."""
    words = [w for w in words if len(w) >= 2 and not (set(w) & _UNSAFE_LIKE)][:MAX_TEST_WORDS]
    if not words:
        return []
    tests = _attempted_test_ids(db, user_id, l2_language_id)
    if not tests:
        return []
    found: list = []
    seen: set = set()
    for word in words:
        for part in _chunks(tests):
            rows = (db.table("test_sentences").select("id, l2_text")
                    .in_("test_id", part).ilike("l2_text", f"%{word}%")
                    .limit(MAX_TEST_SENTENCES).execute()).data or []
            for r in rows:
                text = (r.get("l2_text") or "").strip()
                if not text or _norm(text) in skip or _norm(text) in seen:
                    continue
                seen.add(_norm(text))
                k = text.find(word)
                found.append({"id": r["id"], "text": text, "word": word,
                              "marks": [[k, k + len(word)]] if k >= 0 else []})
                if len(found) >= MAX_TEST_SENTENCES:
                    break
            if len(found) >= MAX_TEST_SENTENCES:
                break
        if len(found) >= MAX_TEST_SENTENCES:
            break
    if found:
        refs = (db.table("test_sentence_references").select("sentence_id, l1_text")
                .in_("sentence_id", [f["id"] for f in found]).eq("l1_language_id", l1_language_id)
                .eq("is_active", True).execute()).data or []
        gloss = {r["sentence_id"]: r.get("l1_text") for r in refs}
        for f in found:
            f["gloss"] = gloss.get(f.pop("id"))
            f["gloss_lang"] = l1_code
    return found


# ---------------------------------------------------------------------------
# The detail view
# ---------------------------------------------------------------------------

def detail(db, *, user_id: str, subtype: str, l2_code: str, l2_language_id: int,
           l1_code: Optional[str], l1_language_id: int) -> dict:
    """Everything the profile page shows when a mistake type is opened."""
    out = {"subtype": subtype, "l2": l2_code, **explainer(subtype, l1_code),
           "word_level": subtype in WORD_LEVEL, "mistakes": [], "words": [],
           "examples": correct_examples(subtype, l2_code, l1_code), "from_your_tests": []}
    subs, passages = _submissions(db, user_id, l2_language_id)
    if not subs:
        return out
    built = []
    for err in _errors(db, list(subs), subtype):
        sub = subs.get(err["submission_id"])
        m = _mistake(err, sub, passages[sub["passage_id"]]) if sub else None
        if m:
            built.append(m)
    merged = _merge(built)
    skip = {_norm(m["_reference"]) for m in built}
    words = []
    for m in merged:
        m.pop("_reference", None)
        ids, variant = m.pop("_ids"), m.pop("_variant")
        if m["corrected_form"]:
            word = {"wrote": m["learner_form"], "use": m["corrected_form"], "times": m["times"]}
            if subtype == "word_choice":
                # newest mistake first, so its variant is the latest answer or guess
                word.update(error_ids=ids[:word_known.MAX_ERRORS], group=word_known.group_of(variant))
            words.append(word)
    out["mistakes"] = merged[:MAX_MISTAKES]
    if subtype in WORD_LEVEL:
        out["words"] = words[:MAX_WORDS]
        try:
            out["from_your_tests"] = _test_sentences(
                db, user_id, l2_language_id, l1_language_id,
                [w["use"] for w in out["words"]], skip, l1_code)
        except Exception as exc:  # noqa: BLE001 - an optional extra
            logger.warning("dt profile: test sentences for %s unavailable: %s", subtype, exc)
    return out
