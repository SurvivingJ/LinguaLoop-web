"""The "did you know this word?" question for wrong-word mistakes (owner decision 2026-12-13).

A ``word_choice`` mistake is either a word the learner did not know, or two words
they know but mixed up. The grader guesses which (``dt_error_instance.explanation_variant``:
``wrong_word`` / ``false_synonym`` / ``wrong_sense``); only the learner knows. Their
answer is stored in what already exists, with no schema change:

* on the mistake: ``explanation_variant`` - "new to me" -> ``wrong_word``; "knew it,
  mixed them up" -> ``false_synonym`` (a ``wrong_sense`` guess is kept: that is a
  mix-up too). The learner's answer replaces the grader's guess.
* on the word, when the corrected word is in the dictionary: "new to me" is one
  wrong word-test answer (the evidence path translation already uses for target
  words, without side effects); "knew it" is the self-report "I already know this"
  of pre-study (ADR-078). Neither adds flashcards. ``user_marked_unknown`` is not
  used: that status is sticky and keeps a word out of practice.

The error profile groups wrong-word mistakes by ``explanation_variant``
(profile_view): ``wrong_word`` -> new words, the others -> mixed-up words.
"""

from __future__ import annotations

import logging
from typing import Optional

from services.dual_translation import word_choice_variant as wcv

logger = logging.getLogger(__name__)

ANSWERS = ("new", "mixed")
MIXED_VARIANTS = ("false_synonym", "wrong_sense")
MAX_ERRORS = 20


class WordKnownError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def group_of(variant: Optional[str]) -> str:
    """``new`` or ``mixed`` for a word_choice mistake's variant (no variant -> new)."""
    return "mixed" if variant in MIXED_VARIANTS else "new"


def _variant_for(answer: str, current: Optional[str]) -> str:
    if answer == "new":
        return "wrong_word"
    return current if current in MIXED_VARIANTS else "false_synonym"


def _senses(db, user_id: str, form: str, l2_code: str, l2_language_id: int) -> list:
    """Dictionary senses of ``form`` in the study language: those the learner already
    has an estimate for, else the first-ranked sense. [] when the word does not resolve."""
    try:
        tokens = wcv._token_candidates(form, l2_code)
    except Exception as exc:  # noqa: BLE001 - fall back to the exact form
        logger.info("dt word-known: tokenizer unavailable for %s: %s", l2_code, exc)
        tokens = []
    candidates = list(dict.fromkeys(wcv._exact_candidates(form) + tokens))
    if not candidates:
        return []
    ids = wcv._resolve_ids(form, l2_code, wcv._fetch_lemma_ids(db, l2_language_id, candidates))
    if not ids:
        return []
    rows = (db.table("dim_word_senses").select("id, vocab_id, sense_rank")
            .in_("vocab_id", sorted(ids)).eq("definition_language_id", l2_language_id)
            .execute()).data or []
    if not rows:
        return []
    sense_ids = [r["id"] for r in rows]
    known = (db.table("user_vocabulary_knowledge").select("sense_id")
             .eq("user_id", user_id).in_("sense_id", sense_ids).execute()).data or []
    have = sorted({k["sense_id"] for k in known})
    if have:
        return have
    first = min(rows, key=lambda r: (r.get("sense_rank") or 99, r["vocab_id"], r["id"]))
    return [first["id"]]


def answer(db, *, user_id: str, error_ids: list, answer: str, knowledge=None) -> dict:
    """Store the learner's answer for their wrong-word mistakes ``error_ids`` (all the
    same pair of words, as the profile merges them).

    Returns ``{group, updated, word_saved}``: ``word_saved`` is None when the word is not
    in the dictionary, False when the vocabulary write failed (the mistake is still
    saved). Raises WordKnownError for a bad request or mistakes that are not the
    learner's wrong-word mistakes."""
    if answer not in ANSWERS:
        raise WordKnownError(400, "BAD_ANSWER", "answer must be 'new' or 'mixed'")
    try:
        ids = list(dict.fromkeys(int(i) for i in (error_ids or [])))
    except (TypeError, ValueError):
        raise WordKnownError(400, "BAD_IDS", "error_ids must be integers") from None
    if not ids or len(ids) > MAX_ERRORS:
        raise WordKnownError(400, "BAD_IDS", f"give 1 to {MAX_ERRORS} mistakes")

    errs = (db.table("dt_error_instance")
            .select("id, submission_id, subtype, corrected_form, explanation_variant")
            .in_("id", ids).execute()).data or []
    if len(errs) != len(ids) or any(e.get("subtype") != "word_choice" for e in errs):
        raise WordKnownError(404, "NOT_FOUND", "mistake not found")
    sub_ids = sorted({e["submission_id"] for e in errs})
    subs = (db.table("dt_submission").select("id, user_id, passage_id")
            .in_("id", sub_ids).execute()).data or []
    if len(subs) != len(sub_ids) or any(s.get("user_id") != user_id for s in subs):
        raise WordKnownError(404, "NOT_FOUND", "mistake not found")
    passages = (db.table("dt_passage").select("id, l2_language_id")
                .in_("id", sorted({s["passage_id"] for s in subs})).execute()).data or []
    l2_ids = {p.get("l2_language_id") for p in passages}
    if len(l2_ids) != 1:
        raise WordKnownError(400, "BAD_IDS", "mistakes from one study language only")
    l2_language_id = l2_ids.pop()

    for e in errs:
        variant = _variant_for(answer, e.get("explanation_variant"))
        if variant != e.get("explanation_variant"):
            db.table("dt_error_instance").update({"explanation_variant": variant}).eq("id", e["id"]).execute()

    word_saved = None
    forms = list(dict.fromkeys((e.get("corrected_form") or "").strip() for e in errs if e.get("corrected_form")))
    if forms:
        word_saved = _save_word(db, user_id, forms, l2_language_id, answer, knowledge)
    return {"group": answer, "updated": len(errs), "word_saved": word_saved}


def _lang_code(language_id: int) -> str:
    from services.dimension_service import DimensionService
    return DimensionService.get_language_code(language_id) or ""


def _save_word(db, user_id, forms, l2_language_id, answer, knowledge) -> Optional[bool]:
    try:
        l2_code = _lang_code(l2_language_id)
        sense_ids: list = []
        for form in forms:
            sense_ids += [s for s in _senses(db, user_id, form, l2_code, l2_language_id) if s not in sense_ids]
    except Exception as exc:  # noqa: BLE001 - the word is an extra; the mistake is saved
        logger.warning("dt word-known: sense lookup failed: %s", exc)
        return False
    if not sense_ids:
        return None
    if knowledge is None:
        from services.vocabulary.knowledge_service import VocabularyKnowledgeService
        knowledge = VocabularyKnowledgeService(db)
    if answer == "new":
        rows = knowledge.update_from_word_tests_batch(
            user_id=user_id, language_id=l2_language_id,
            results=[{"sense_id": s, "is_correct": False} for s in sense_ids], side_effects=False)
        return bool(rows)
    rows = knowledge.update_from_self_report_batch(user_id=user_id, language_id=l2_language_id,
                                                   sense_ids=sense_ids)
    return rows is not None
