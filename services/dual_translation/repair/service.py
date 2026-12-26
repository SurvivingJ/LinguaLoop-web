"""Guided-repair orchestration used by ``routes/dt_repair.py`` and ``hooks.py``
(tech 3.3, 4, 7). Routes stay thin: they authenticate, check the flag and map
``RepairError`` to an error response; every rule lives here.

Model boundary: ``recheck.recheck_sentence``. DB boundary: ``store`` (plus
``budget`` and ``sentences.l1_context``). Clock: ``_now()``; learner-local day:
``_local_today()``.
"""

from __future__ import annotations

import logging
import math
import re
import unicodedata
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from services.dual_translation import atomic_save
from services.dual_translation.repair import (
    budget, classify, drill, hints, marks, planner, recheck, scheduling, sentences, settings, store,
)
from services.dual_translation.tier0 import _normalize_l2

logger = logging.getLogger(__name__)

PASS = "repair_pass"
DAILY = "daily_practice"
SURFACES = (PASS, DAILY)
SINCE_PREV_MAX_MS = 3_600_000
PASS_OUTCOMES_FIXED = ("self_repaired", "repaired_alternative")


class RepairError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


# ---------------------------------------------------------------------------
# Small helpers (monkeypatchable)
# ---------------------------------------------------------------------------

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _local_today(db, user_id: str, l2_language_id: int) -> date:
    from services import day_boundary
    return date.fromisoformat(day_boundary.plan_today_iso(db, user_id, l2_language_id))


def _local_date_of(db, user_id: str, l2_language_id: int, instant) -> Optional[str]:
    """Learner-local ISO date of an instant (``from_date``)."""
    try:
        from services import day_boundary
        tz = day_boundary.plan_timezone(db, user_id, l2_language_id)
        return day_boundary.local_today_iso(tz, scheduling._ts(instant))
    except Exception:  # noqa: BLE001
        return str(instant)[:10] if instant else None


def _lang_code(language_id) -> Optional[str]:
    try:
        from services.dimension_service import DimensionService
        code = DimensionService.get_language_code(language_id)
        if code:
            return code
    except Exception:  # noqa: BLE001
        pass
    from services.dual_translation.sentence_refs import LANG_CODE
    return LANG_CODE.get(language_id)


def _taxonomy(db) -> Optional[dict]:
    try:
        from services.dual_translation import grader_cascade
        return grader_cascade.get_active_taxonomy(db)
    except Exception:  # noqa: BLE001 - only a label fallback
        return None


def _credit(db, user_id, language_id, seconds, source_table, source_id) -> None:
    from services.study_time import credit_study_time
    credit_study_time(db, user_id, language_id, "dual_translation", seconds, source_table, source_id)


def normalize_text(value: str) -> str:
    """Tech 4.6 input normalisation: NFC, line breaks/tabs -> space, runs of
    spaces collapsed, trimmed."""
    text = unicodedata.normalize("NFC", value)
    text = re.sub(r"\r\n|\n|\r|\t", " ", text)
    return re.sub(r" {2,}", " ", text).strip()


def _since_prev(body: dict) -> Optional[int]:
    value = (body or {}).get("since_prev_ms")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return int(max(0, min(SINCE_PREV_MAX_MS, value)))


def _opt_ms(value) -> Optional[int]:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        return None
    return int(min(value, 2_000_000_000))


def _surface(body: dict) -> str:
    surface = (body or {}).get("surface")
    if surface not in SURFACES:
        raise RepairError(400, "BAD_REQUEST", "surface must be 'repair_pass' or 'daily_practice'")
    return surface


def _iso(dt: datetime) -> str:
    return dt.isoformat()


# ---------------------------------------------------------------------------
# Context, rungs, steps
# ---------------------------------------------------------------------------

class _Loaded:
    """Everything a batch of items is served from, read once for all of them: the number
    of queries does not depend on the number of items."""

    def __init__(self, db, items: list):
        sids = {i["submission_id"] for i in items}
        self.submissions = store.get_submissions(db, sids)
        self.passages = store.get_passages(db, {s["passage_id"] for s in self.submissions.values()})
        self.windows: dict = {}
        self.errors: dict = {}
        try:
            self.errors = store.get_error_rows_for(db, sids)
        except Exception as exc:  # noqa: BLE001 - served without marks, like a single item
            logger.warning("dt_repair: error rows unavailable for a batch: %s", exc)
        try:
            self.windows = sentences.load_l1_texts(db, [
                sentences.window_of(self.passages.get(s["passage_id"]) or {}, s["l1_language_id"])
                for s in self.submissions.values()])
        except Exception as exc:  # noqa: BLE001 - prompts are optional
            logger.warning("dt_repair: L1 prompts unavailable for a batch: %s", exc)


def _current_pair(item: dict, model: list) -> Optional[sentences.PairModel]:
    """The item's sentence in the passage as it reads now. A passage's text can be
    rewritten after it was graded; the reference offsets stored on the item then point
    into the old text, but the learner's sentence has not moved."""
    start, end = item["repro_start"], item["repro_end"]

    def shared(pm):
        return min(end, pm.repro_end) - max(start, pm.repro_start)

    best = max(model, key=shared, default=None)
    return best if best is not None and shared(best) > 0 else None


def _ctx(db, item: dict, loaded: Optional[_Loaded] = None) -> dict:
    sid = item["submission_id"]
    sub = loaded.submissions.get(sid) if loaded else store.get_submission(db, sid)
    if not sub:
        raise RepairError(404, "NOT_FOUND", "submission not found")
    pid = sub["passage_id"]
    passage = loaded.passages.get(pid) if loaded else store.get_passage(db, pid)
    if not passage:
        raise RepairError(404, "NOT_FOUND", "passage not found")
    reproduction = sub.get("reproduction") or ""
    gold = passage.get("l2_text") or ""
    model = sentences.sentence_model(gold, reproduction)
    pair = _current_pair(item, model) or _pair(item)
    return {
        "submission": sub, "passage": passage, "model": model, "pair": pair,
        "learner": reproduction[item["repro_start"]:item["repro_end"]],
        "reference": gold[pair.ref_start:pair.ref_end],
        "l1_id": sub["l1_language_id"], "l2_id": passage["l2_language_id"],
        "l1": _lang_code(sub["l1_language_id"]) or "en", "l2": _lang_code(passage["l2_language_id"]) or "en",
    }


def _pair(item: dict) -> sentences.PairModel:
    return sentences.PairModel(item["sentence_index"], item["repro_start"], item["repro_end"],
                               item["ref_start"], item["ref_end"], item["ref_start"], item["ref_end"])


def _rungs(item: dict) -> list:
    if item.get("step_kind") in ("direct", "unsure"):
        return []
    return hints.rungs(item.get("ladder"), bool(item.get("location_available")))


def _cap(surface: str) -> int:
    return settings.DT_REPAIR_CHECK_CAP_DAILY if surface == DAILY else settings.DT_REPAIR_CHECK_CAP_PASS


def _current_text(item: dict, ctx: dict) -> str:
    return item.get("last_text") or ctx["learner"]


def _where(item: dict, ctx: dict) -> Optional[dict]:
    """The Where object when the learner is entitled to it (rung 1 taken, or an
    unsure step with a location)."""
    rungs = _rungs(item)
    entitled = ((int(item.get("hint_level") or 0) >= 1 and 1 in rungs)
                or (item.get("step_kind") == "unsure" and item.get("location_available"))
                or _issue_shown(item))
    if not entitled or not isinstance(item.get("active"), dict):
        return None
    return classify.where_for(item["active"], _current_text(item, ctx))


def _issue_shown(item: dict) -> bool:
    """From the Nth failed check of a sitting on, the issue in the text just checked
    (where it is, what kind) is shown without a hint being asked."""
    return (bool(item.get("last_text"))
            and int(item.get("checks_used") or 0) >= settings.DT_REPAIR_FREE_WHERE_AFTER_FAILS)


def _issue_kind(db, item: dict, ctx: dict) -> Optional[dict]:
    """The kind label of the error flagged in the text just checked, once it is shown."""
    subtype = (item.get("active") or {}).get("subtype") if isinstance(item.get("active"), dict) else None
    if not subtype or not _issue_shown(item):
        return None
    text, lang = hints.render_kind(subtype, ctx["l1"], _taxonomy(db))[:2]
    return {"text": text, "lang": lang}


def _hints_used(item: dict, surface: str) -> int:
    rungs = _rungs(item)
    used = sum(1 for r in rungs if r <= int(item.get("hint_level") or 0))
    if surface == DAILY and 1 in rungs and used:
        used -= 1  # the daily sitting opens with the location already shown (SPEC 8.3)
    return used


def _pass_closed(item: dict) -> bool:
    return item.get("outcome") is not None


FLOW_EDIT = "edit"
FLOW_RETRANSLATE = "retranslate"


def _flow(surface: str, prompt_l1: Optional[str]) -> str:
    """How a step is worked (tech 4.2 ``flow``). ``retranslate`` (daily practice only): the
    learner is shown their mistake, then the sentence in their own language and an empty
    box to translate it again. It needs the sentence-level L1 prompt - the whole-passage
    fallback does not say which sentence to translate - and falls back to ``edit`` (the
    pre-filled "fix your sentence" box, which is also what the repair pass uses) without
    one."""
    if surface == DAILY and (prompt_l1 or "").strip():
        return FLOW_RETRANSLATE
    return FLOW_EDIT


def _step(item: dict, ctx: dict, *, surface: str, prompt_l1: Optional[str], position: int,
          state: Optional[str] = None, outcome: Optional[str] = None,
          from_date: Optional[str] = None, prompt_l1_passage: Optional[str] = None,
          learner_marks: Optional[list] = None, reasons: Optional[list] = None) -> dict:
    """The tech 4.2 Step. ``l1``/``l2`` are the item's own languages (a daily set can mix
    passages); ``prompt_l1_passage`` is the whole L1 passage, sent on daily items only and
    only when the sentence-level ``prompt_l1`` could not be resolved (the repair pass sends
    it once on the session instead). ``learner_marks`` (retranslate steps only): where the
    flagged parts of ``learner_sentence`` are, and ``reasons`` why, for the "your mistake"
    screen."""
    if surface == PASS:
        state = state or ("closed" if _pass_closed(item) else "open")
        outcome = item.get("outcome") if outcome is None else outcome
    closed = (state or "open") == "closed"
    flow = _flow(surface, prompt_l1)
    return {
        "item_id": item["id"],
        "position": position,
        "sentence_index": item["sentence_index"],
        "step_kind": item["step_kind"],
        "ladder": item["ladder"],
        "prompt_l1": prompt_l1,
        "learner_sentence": ctx["learner"],
        "hint_rungs": _rungs(item),
        "hint_level": int(item.get("hint_level") or 0),
        # A closed step's target offsets no longer describe its text: no underline.
        "where": None if closed else _where(item, ctx),
        "last_text": item.get("last_text"),
        "checks_used": int(item.get("checks_used") or 0),
        "check_cap": _cap(surface),
        "state": state or "open",
        "outcome": outcome,
        "from_date": from_date,
        "l1": ctx.get("l1"),
        "l2": ctx.get("l2"),
        "prompt_l1_passage": (prompt_l1_passage if surface == DAILY and not prompt_l1 else None),
        "flow": flow,
        "learner_marks": learner_marks if flow == FLOW_RETRANSLATE else None,
        "reasons": reasons if flow == FLOW_RETRANSLATE else None,
    }


def _prompts_for(db, ctx: dict, loaded: Optional[_Loaded] = None):
    sub, passage = ctx["submission"], ctx["passage"]
    model = ctx.get("model")
    if model is None:
        model = sentences.sentence_model(passage.get("l2_text") or "", sub.get("reproduction") or "")
    # Passages are sentence windows: their L1 text comes from the sentence
    # references inside l1_context. (The whole-passage reference table is gone.)
    return sentences.l1_context(db, passage=passage, gold_l2=passage.get("l2_text") or "",
                                l1_language_id=ctx["l1_id"], l1_code=ctx["l1"], model=model,
                                l1_passage_text=None, loaded=loaded.windows if loaded else None)


def _prompt_for(db, ctx: dict, loaded: Optional[_Loaded] = None) -> tuple:
    """(the item's L1 prompt sentence or None, the whole L1 passage or None)."""
    prompts, whole = _prompts_for(db, ctx, loaded)
    return _at(prompts, ctx["pair"].index), whole


def _event(db, item: dict, surface: str, kind: str, body: Optional[dict] = None, **fields) -> None:
    """Record one event; recording never blocks the learner (except the
    idempotency conflict, which the caller handles)."""
    row = {
        "item_id": item["id"], "user_id": item["user_id"], "surface": surface,
        "sitting": int(item.get("sitting") or 0), "kind": kind,
        "hint_level": int(item.get("hint_level") or 0), "since_prev_ms": _since_prev(body or {}),
    }
    row.update({k: v for k, v in fields.items() if v is not None})
    try:
        store.insert_event(db, row)
    except store.DuplicateCheck:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning("dt_repair: event %s for item %s not recorded: %s", kind, item["id"], exc)


# ---------------------------------------------------------------------------
# Answer object (tech 4.7)
# ---------------------------------------------------------------------------

def _merge(spans: list) -> list:
    out: list = []
    for s, e in sorted(spans):
        if out and s <= out[-1][1]:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return out


def _first_sentence(text: str, limit: int = 160) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    m = re.search(r"^(.+?[.!?。！？])(\s|$)", text)
    return (m.group(1) if m else text[:limit]).strip()


def _sentence_rows(db, item: dict, loaded: Optional[_Loaded] = None, *, what: str = "the answer") -> list:
    """The submission's error rows that belong to the item's sentence."""
    try:
        sid = item["submission_id"]
        rows = loaded.errors.get(sid, []) if loaded else store.get_error_rows(db, sid)
        return [r for r in rows if r.get("sentence_index") == item["sentence_index"]]
    except Exception as exc:  # noqa: BLE001
        logger.warning("dt_repair: error rows unavailable for %s: %s", what, exc)
        return []


def _mark(row: dict, item: dict, ctx: dict) -> Optional[tuple]:
    """(learner span, answer span or None) of one error: only the part that differs, local
    to each sentence, a zero-width ``(p, p)`` where a word is left out. None when the error
    marks the whole sentence and so has no location. The answer span is None when the
    passage was rewritten since and no longer has the stored correction there."""
    if row.get("correction_source") == "reference_sentence" or row.get("span_source") == "sentence":
        return None
    ls = sentences.local_span(row.get("span_reproduction"), item["repro_start"], item["repro_end"])
    if ls is None:
        return None
    corrected = row.get("corrected_form") or ""
    mine, right = marks.narrow(ctx["learner"][ls[0]:ls[1]], corrected, ctx["l2"])
    pair = ctx["pair"]
    rs = sentences.local_span(row.get("span_reference"), pair.ref_start, pair.ref_end)
    if rs is not None:
        rs = ((rs[0] + right[0], rs[0] + right[1])
              if ctx["reference"][rs[0]:rs[1]] == corrected else None)
    return (ls[0] + mine[0], ls[0] + mine[1]), rs


def _learner_marks(rows: list, item: dict, ctx: dict) -> list:
    """Where the flagged parts sit in the learner's original sentence, merged. Nothing when
    they would cover all of it: that says nothing about where the mistake is."""
    spans = [found[0] for found in (_mark(r, item, ctx) for r in rows) if found]
    return [] if marks.covers_all(spans, ctx["learner"]) else _merge(spans)


MAX_REASONS = 3


def _mistake(rows: list, item: dict, ctx: dict) -> tuple:
    """(marks, reasons) of the "your mistake" screen, never the correction: where the
    flagged parts are and, for the most serious ones, what is wrong there."""
    reasons = []
    for r in sorted(rows, key=planner.error_sort_key)[:MAX_REASONS]:
        reasons.append(marks.reason(
            r, learner_sentence=ctx["learner"], reference=ctx["reference"],
            fragment=(r.get("learner_form") or "") if _mark(r, item, ctx) else "",
            l1_code=ctx["l1"], l2_code=ctx["l2"]))
    return _learner_marks(rows, item, ctx), reasons


def _last_attempt(item: dict, ctx: dict) -> dict:
    """The learner's latest checked attempt, its flagged part marked, and the same
    attempt with that part corrected (tech 4.7 ``last_*`` / ``corrected_*``). Empty
    when nothing was checked this sitting. The corrected sentence is left out when the
    flag has no usable location or the correction is the whole reference sentence."""
    last = item.get("last_text")
    if not last:
        return {}
    out = {"last_sentence": last, "last_marks": [], "corrected_sentence": None, "corrected_marks": []}
    active = item.get("active") if isinstance(item.get("active"), dict) else {}
    if active.get("span_source") not in planner.LOCATABLE_SOURCES:
        return out
    start = active.get("start")
    span = classify.locate(last, active.get("form") or "", ctx["l2"],
                           start if isinstance(start, int) else None)
    if span is None and isinstance(start, int) and start == active.get("end") and 0 <= start <= len(last):
        span = (start, start)  # an omission: a zero-width mark where the words belong
    if span is None:
        return out
    out["last_marks"] = [list(span)]
    corrected = active.get("corrected_form") or ""
    if corrected and corrected in ctx["reference"] and active.get("correction_source") != "reference_sentence":
        a, b = span
        out["corrected_sentence"] = last[:a] + corrected + last[b:]
        out["corrected_marks"] = [[a, a + len(corrected)]]
    return out


def _attempt_shown(outcome: Optional[str]) -> bool:
    """Whether the answer screen of an episode closed with ``outcome`` shows the latest
    attempt: not when that attempt was itself accepted (its flag no longer applies)."""
    return outcome not in ("self_repaired", "repaired_alternative", "unsure_revised", "unsure_dismissed")


def _ask_words(rows: list, reference: str) -> list:
    """The sentence's wrong-word mistakes with a one-word-or-phrase correction, for the
    answer screen's "did you know this word?" (services/dual_translation/word_known.py)."""
    out, seen = [], set()
    for r in rows:
        word = (r.get("corrected_form") or "").strip()
        if (r.get("subtype") != "word_choice" or not word or word not in reference or r.get("id") is None
                or r.get("correction_source") == "reference_sentence" or r.get("span_source") == "sentence"):
            continue
        if word in seen:
            continue
        seen.add(word)
        out.append({"error_id": r["id"], "word": word, "wrote": (r.get("learner_form") or "").strip()})
    return out[:3]


def _answer(db, item: dict, ctx: dict, heading: str, *, with_attempt: bool = False) -> dict:
    rows = _sentence_rows(db, item)
    learner_marks = [m for m in _learner_marks(rows, item, ctx) if m[1] > m[0]]
    answer_marks = [found[1] for found in (_mark(r, item, ctx) for r in rows)
                    if found and found[1] and found[1][1] > found[1][0]]
    primary = next((r for r in rows if r.get("id") == item.get("error_id")), rows[0] if rows else {})
    if (primary.get("corrected_form") or "") not in ctx["reference"]:
        explanation = ""  # it names a wording the rewritten passage no longer has
    elif primary.get("explanation_source") == "model" and primary.get("model_note"):
        explanation = primary["model_note"]
    else:
        explanation = primary.get("explanation") or ""
    explanation = _first_sentence(explanation)
    explanation_lang = ctx["l1"]
    if not explanation:
        # the kind label may itself fall back to English: say so
        explanation, explanation_lang = hints.render_kind(item.get("subtype") or "", ctx["l1"], None)[:2]
    answer = {
        "heading": heading,
        "learner_sentence": ctx["learner"],
        "learner_marks": learner_marks,
        "answer_sentence": ctx["reference"],
        "answer_marks": _merge(answer_marks),
        "explanation": explanation,
        "explanation_lang": explanation_lang,
        "l2": ctx["l2"],
        "last_sentence": None, "last_marks": [], "corrected_sentence": None, "corrected_marks": [],
        "ask_words": [] if heading == "no_issue" else _ask_words(rows, ctx["reference"]),
    }
    if with_attempt and heading != "no_issue":
        answer.update(_last_attempt(item, ctx))
    return answer


def _attempts(db, item: dict, ctx: dict) -> Optional[dict]:
    """Every attempt at the sentence this sitting - the original first, then each
    checked revision with what was flagged in it - and the kinds of mistake that
    came up in more than one (tech 4.8). None when nothing was checked."""
    try:
        events = store.check_events(db, item["id"], int(item.get("sitting") or 0))
    except Exception as exc:  # noqa: BLE001 - the review is optional
        logger.warning("dt_repair: attempts of item %s unavailable: %s", item["id"], exc)
        return None
    checked = [e for e in events if e.get("text") and e.get("result") in
               (classify.FIXED, classify.NO_ISSUE, classify.STILL)]
    if not checked:
        return None
    taxonomy = _taxonomy(db)
    labels: dict = {}

    def kind(slug):
        if slug not in labels:
            text, lang = hints.render_kind(slug, ctx["l1"], taxonomy)[:2]
            labels[slug] = {"slug": slug, "text": text, "lang": lang}
        return labels[slug]

    original = {"text": ctx["learner"], "result": "original",
                "marks": _learner_marks(_sentence_rows(db, item, what="the attempts"), item, ctx),
                "kinds": [item["subtype"]] if item.get("subtype") else []}
    attempts = [original]
    for ev in checked:
        text = ev["text"]
        marks, kinds = [], []
        if ev["result"] == classify.STILL:
            for e in (ev.get("result_detail") or {}).get("e") or []:
                if not isinstance(e, (list, tuple)) or len(e) < 4:
                    continue
                slug, _sev, a, b = e[0], e[1], e[2], e[3]
                if slug and slug not in kinds:
                    kinds.append(slug)
                if isinstance(a, int) and isinstance(b, int) and 0 <= a <= b <= len(text):
                    marks.append([a, b])
        attempts.append({"text": text, "result": ev["result"], "marks": _merge(marks), "kinds": kinds})
    counts: dict = {}
    for at in attempts:
        for slug in at["kinds"]:
            counts[slug] = counts.get(slug, 0) + 1
    common = [{**kind(slug), "count": n}
              for slug, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])) if n >= 2]
    for at in attempts:
        at["kinds"] = [kind(slug) for slug in at["kinds"]]
    return {"attempts": attempts, "common": common}


def _heading(outcome: Optional[str]) -> str:
    if outcome == "repaired_alternative":
        return "no_issue"
    if outcome == "disputed":
        return "disputed"
    return "compare"


# ---------------------------------------------------------------------------
# Loading + ownership
# ---------------------------------------------------------------------------

def _owned_item(db, user_id: str, item_id: int) -> dict:
    item = store.get_item(db, item_id)
    if not item:
        raise RepairError(404, "NOT_FOUND", "item not found")
    if item.get("user_id") != user_id:
        raise RepairError(403, "NOT_OWNER", "this item does not belong to you")
    return item


def _owned_session(db, user_id: str, session_id: int) -> dict:
    session = store.get_session(db, session_id)
    if not session:
        raise RepairError(404, "NOT_FOUND", "session not found")
    if session.get("user_id") != user_id:
        raise RepairError(403, "NOT_OWNER", "this session does not belong to you")
    return session


def _owned_submission(db, user_id: str, submission_id: int) -> dict:
    sub = store.get_submission(db, submission_id)
    if not sub:
        raise RepairError(404, "NOT_FOUND", "submission not found")
    if sub.get("user_id") != user_id:
        raise RepairError(403, "NOT_OWNER", "this submission does not belong to you")
    return sub


def _require_open(db, item: dict, surface: str, *, opened_code: str = "NOT_OPENED") -> None:
    """repair_pass: open session and open item. daily: a sitting in progress."""
    if surface == PASS:
        if _pass_closed(item):
            raise RepairError(409, "ITEM_CLOSED", "this sentence is already closed")
        session = store.get_session(db, item["session_id"])
        if not session or session.get("status") != "open":
            raise RepairError(409, "SESSION_CLOSED", "this repair session is closed")
    else:
        if not item.get("sitting_open"):
            raise RepairError(409, opened_code, "open the item first")


# ---------------------------------------------------------------------------
# Session creation (hooks) and payloads
# ---------------------------------------------------------------------------

def start_session(db, *, user_id: str, submission: dict, passage: dict, reproduction: str,
                  grade: dict) -> Optional[dict]:
    """Plan and persist a session for a freshly graded submission. Returns the
    session row, or None when the grade is not eligible (today's flow)."""
    ok, _ = planner.is_eligible_trace(grade, grade.get("errors") or [])
    if not ok:
        return None
    errors = store.get_error_rows(db, submission["id"]) if grade.get("errors") else []
    model = sentences.sentence_model(passage.get("l2_text") or "", reproduction or "")
    result = planner.plan(grade, errors, model, passage.get("age_tier"))
    if not result["eligible"]:
        logger.info("dt_repair: submission %s not eligible (%s)", submission["id"], result["reason"])
        return None
    now = _now()
    status = result["status"]
    trace = grade.get("grader_trace") or {}
    planned = result["steps"] or result["direct_items"]
    session_row = {
        "submission_id": submission["id"], "user_id": user_id,
        "l2_language_id": passage["l2_language_id"], "l1_language_id": submission["l1_language_id"],
        "status": status, "n_sentences": result["n_sentences"], "n_flagged": result["n_flagged"],
        "n_steps": len(result["steps"]), "grade_tier": trace.get("tier"),
        "prompt_version": (trace.get("single_call") or {}).get("prompt_version"),
        "hint_version": hints.version(), "settings": settings.snapshot(),
    }
    if status in (planner.STATUS_CLEAN, planner.STATUS_BYPASSED):
        session_row["finished_at"] = _iso(now)
        session_row["total_ms"] = 0
    local_today = _local_today(db, user_id, passage["l2_language_id"]) if status == planner.STATUS_BYPASSED else None
    rows = []
    for p in planned:
        pm = model[p["sentence_index"]]
        err = p["error"]
        span = p["span"]
        active = {k: v for k, v in p["active"].items() if k != "model_note"}
        row = {
            "user_id": user_id, "submission_id": submission["id"],
            "error_id": err["id"], "l2_language_id": passage["l2_language_id"],
            "sentence_index": p["sentence_index"], "step_order": p["step_order"],
            "step_kind": p["step_kind"], "ladder": p["ladder"],
            "location_available": bool(p["location_available"]),
            "subtype": err.get("subtype") or "", "severity": err.get("severity") or "minor",
            "confidence": err.get("confidence"),
            "repro_start": pm.repro_start, "repro_end": pm.repro_end,
            "ref_start": pm.ref_start, "ref_end": pm.ref_end,
            "span_start": span[0] if span else None, "span_end": span[1] if span else None,
            "active": active,
        }
        if status == planner.STATUS_BYPASSED:
            row.update(outcome="shown_directly", answer_reason="direct", max_hint_level=4,
                       hint_level=4, closed_at=_iso(now), n_checks=0, time_ms=0,
                       **scheduling.first_queue_state(local_today, now))
        rows.append(row)

    # ADR-061: the session and its items in ONE transaction under a per-submission lock
    # (migrations/dt_transactional_save.sql). An existing session is returned as it is and gets
    # items only while it has none.
    return atomic_save.save_repair_session(db, session_row, rows)


def summary(items: list) -> dict:
    return {
        "fixed_yourself": sum(1 for i in items if i.get("outcome") in PASS_OUTCOMES_FIXED),
        "needed_help": sum(1 for i in items if i.get("outcome") == "answer_shown"),
        "saved_to_practice": sum(1 for i in items if i.get("queued_at")),
    }


def session_payload(db, session: dict, items: Optional[list] = None) -> dict:
    """The tech 4.2 session object."""
    if items is None:
        items = store.get_items(db, session["id"])
    sub = store.get_submission(db, session["submission_id"]) or {}
    passage = store.get_passage(db, sub.get("passage_id")) if sub else None
    status = session.get("status")
    l1 = _lang_code(session.get("l1_language_id")) or "en"
    l2 = _lang_code(session.get("l2_language_id")) or "en"
    steps = []
    prompts, whole = [], None
    if passage:
        ctx0 = {"submission": sub, "passage": passage, "l1_id": session["l1_language_id"], "l1": l1}
        prompts, whole = _prompts_for(db, ctx0)
    n_sentences = int(session.get("n_sentences") or 0)
    if status in ("open", "finished", "abandoned") and passage:
        reproduction = sub.get("reproduction") or ""
        gold = passage.get("l2_text") or ""
        ordered = sorted((i for i in items if i.get("step_order") is not None), key=lambda i: i["step_order"])
        for item in ordered:
            ctx = {"learner": reproduction[item["repro_start"]:item["repro_end"]],
                   "reference": gold[item["ref_start"]:item["ref_end"]], "l1": l1, "l2": l2}
            idx = item["sentence_index"]
            steps.append(_step(item, ctx, surface=PASS, prompt_l1=prompts[idx] if idx < len(prompts) else None,
                               position=item["step_order"]))
    clean = status == "finished" and int(session.get("n_flagged") or 0) == 0
    if status == "bypassed":
        steps = []
    return {
        "session_id": session["id"],
        "submission_id": session["submission_id"],
        "status": status,
        "clean": clean,
        "surface": PASS,
        "l1": l1,
        "l2": l2,
        "n_sentences": n_sentences,
        "n_clean": max(0, n_sentences - int(session.get("n_flagged") or 0)),
        "prompt_l1_passage": whole,
        "auto_advance_ms": settings.DT_REPAIR_AUTO_ADVANCE_MS,
        "steps": steps,
        "summary": summary(items) if status != "open" else None,
    }


def redact(contract: dict) -> dict:
    """Tech 3.3: what the submit response carries while a session is open."""
    out = {
        "scores": contract.get("scores"),
        "overall_band": contract.get("overall_band"),
        "provisional": bool(contract.get("provisional", False)),
        "errors": [], "diff": [], "highlights": [],
        "redacted": True,
        "n_errors": len(contract.get("errors") or []),
    }
    if "target_words" in contract:
        out["target_words"] = contract["target_words"]
    return out


def _is_stale(session: dict, now: datetime) -> bool:
    created = scheduling._ts(session.get("created_at"))
    return bool(created and now - created > timedelta(hours=settings.DT_REPAIR_SESSION_STALE_HOURS))


def finish_stale(db, user_id: str, limit: int = settings.DT_REPAIR_STALE_PER_CALL) -> int:
    """Finish this user's open sessions older than the stale window as
    ``abandoned`` (tech 7.4). Best effort; returns how many."""
    now = _now()
    done = 0
    try:
        for session in store.open_sessions(db, user_id):
            if done >= limit:
                break
            if _is_stale(session, now):
                _finish_session(db, session, status="abandoned", closed_early=None, body={})
                done += 1
    except Exception as exc:  # noqa: BLE001
        if store.is_missing_table_error(exc):
            raise  # the caller (hooks / routes) handles a missing migration once
        logger.warning("dt_repair: finishing stale sessions failed: %s", exc)
    return done


# ---------------------------------------------------------------------------
# Closing
# ---------------------------------------------------------------------------

def _close(db, item: dict, ctx: dict, surface: str, outcome: str, *, answer_reason: Optional[str] = None,
           body: Optional[dict] = None, event_kind: Optional[str] = None, extra: Optional[dict] = None) -> None:
    """Close the current episode (repair-pass item, or daily sitting): write the
    action event (if any) and ``episode_closed``, update the row, queue it."""
    body = body or {}
    now = _now()
    if outcome in ("answer_shown", "shown_directly"):
        item["hint_level"] = 4
    opened = scheduling._ts(item.get("opened_at"))
    time_ms = int((now - opened).total_seconds() * 1000) if opened else None
    if event_kind:
        _event(db, item, surface, event_kind, body, **(extra or {}))
    fields: dict = {"hint_level": int(item.get("hint_level") or 0), "sitting_open": False,
                    "check_lock_until": None}
    level = int(item.get("hint_level") or 0)
    if surface == PASS:
        max_level = max(int(item.get("max_hint_level") or 0), level)
        fields.update(outcome=outcome, answer_reason=answer_reason, max_hint_level=max_level,
                      closed_at=_iso(now), time_ms=time_ms, n_checks=int(item.get("n_checks") or 0))
        if scheduling.queued_on_close(item.get("step_kind"), outcome, max_level):
            fields.update(scheduling.first_queue_state(_local_today(db, item["user_id"], item["l2_language_id"]), now))
    else:
        fields.update(scheduling.after_sitting(
            outcome=outcome, sitting_max_hint=level, sitting=int(item.get("sitting") or 0),
            failed_sittings=int(item.get("failed_sittings") or 0),
            hinted_sittings=int(item.get("hinted_sittings") or 0),
            local_today=_local_today(db, item["user_id"], item["l2_language_id"]),
            dismissed=bool(body.get("closed_early"))))
        fields["last_practiced_at"] = _iso(now)
        max_level = level
    item.update(fields)
    _event(db, item, surface, "episode_closed", None, result_detail={
        "o": outcome, "t": time_ms,
        "n": int(item.get("n_checks") or 0) if surface == PASS else int(item.get("checks_used") or 0),
        "a": answer_reason, "h": max_level})
    store.update_item(db, item["id"], fields)
    if surface == DAILY:
        event_id = _parse_event_id(body.get("client_event_id"))
        seconds = min(settings.DT_REPAIR_DAILY_CREDIT_MAX_S, _seconds(body.get("active_ms")))
        if event_id and seconds > 0:
            _credit(db, item["user_id"], item["l2_language_id"], seconds, "dt_repair_event", event_id)


def _parse_event_id(value) -> Optional[str]:
    from services.study_time import parse_client_event_id
    return parse_client_event_id(value)


def _seconds(active_ms) -> int:
    from services.study_time import clamp_active_ms
    return clamp_active_ms("dual_translation", active_ms)


def _daily_last_outcome(db, item: dict) -> Optional[str]:
    try:
        ev = store.last_episode_event(db, item["id"])
    except Exception:  # noqa: BLE001
        return None
    return ((ev or {}).get("result_detail") or {}).get("o") if ev and int(ev.get("sitting") or 0) > 0 else None


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

def get_session(db, user_id: str, submission_id: int) -> dict:
    _owned_submission(db, user_id, submission_id)
    session = store.get_session_by_submission(db, submission_id)
    if not session:
        raise RepairError(404, "NO_SESSION", "this submission has no repair session")
    if session.get("status") == "open" and _is_stale(session, _now()):
        _finish_session(db, session, status="abandoned", closed_early=None, body={})
        session = store.get_session(db, session["id"]) or session
    return session_payload(db, session)


def open_item(db, user_id: str, item_id: int, body: dict) -> dict:
    item = _owned_item(db, user_id, item_id)
    surface = _surface(body)
    ctx = _ctx(db, item)
    now = _now()
    if surface == PASS:
        _require_open(db, item, PASS)
        if not item.get("opened_at"):
            item["opened_at"] = _iso(now)
            store.update_item(db, item["id"], {"opened_at": item["opened_at"]})
            _event(db, item, PASS, "step_opened", body)
        return {"step": _step(item, ctx, surface=PASS, prompt_l1=_prompt_for(db, ctx)[0],
                              position=item.get("step_order") or 0)}

    opened = scheduling._ts(item.get("opened_at"))
    resume = (item.get("sitting_open") and opened is not None
              and now - opened < timedelta(hours=settings.DT_REPAIR_SITTING_RESUME_HOURS))
    if not resume:
        if item.get("sitting_open"):
            # An abandoned sitting (> 2 h): record it as skipped and start afresh
            # now. The item was due when that sitting opened, so no due check and
            # no rescheduling (that would push it to tomorrow).
            _event(db, item, DAILY, "skipped", {})
            _event(db, item, DAILY, "episode_closed", None, result_detail={
                "o": "skipped", "t": None, "n": int(item.get("checks_used") or 0), "a": None,
                "h": int(item.get("hint_level") or 0)})
        else:
            local_today = _local_today(db, user_id, item["l2_language_id"])
            if not scheduling.is_due(item, local_today, now):
                raise RepairError(409, "NOT_DUE", "this item is not due")
        rungs = _rungs(item)
        fields = {
            "sitting": int(item.get("sitting") or 0) + 1, "sitting_open": True,
            "hint_level": 1 if 1 in rungs else 0, "checks_used": 0, "calls_used": 0,
            "last_text": None, "active": _original_active(db, item), "opened_at": _iso(now),
        }
        item.update(fields)
        store.update_item(db, item["id"], fields)
        _event(db, item, DAILY, "step_opened", body)
    prompt, whole = _prompt_for(db, ctx)
    return {"step": _step(item, ctx, surface=DAILY, prompt_l1=prompt,
                          position=0, prompt_l1_passage=whole,
                          from_date=_local_date_of(db, user_id, item["l2_language_id"],
                                                   ctx["submission"].get("created_at")),
                          **_mistake_if_retranslate(db, item, ctx, prompt))}


def _at(seq, idx):
    return seq[idx] if seq and 0 <= idx < len(seq) else None


def _mistake_if_retranslate(db, item: dict, ctx: dict, prompt_l1: Optional[str],
                            loaded: Optional[_Loaded] = None) -> dict:
    """The "your mistake" screen of a daily step (``_step`` arguments), read only when the
    step is worked as a re-translation (otherwise nothing shows it)."""
    if _flow(DAILY, prompt_l1) != FLOW_RETRANSLATE:
        return {}
    rows = _sentence_rows(db, item, loaded, what="the mistake screen")
    learner_marks, reasons = _mistake(rows, item, ctx)
    return {"learner_marks": learner_marks, "reasons": reasons}


def _original_active(db, item: dict, loaded: Optional[_Loaded] = None) -> dict:
    try:
        sid = item["submission_id"]
        rows = loaded.errors.get(sid, []) if loaded else store.get_error_rows(db, sid)
        err = next((r for r in rows if r.get("id") == item.get("error_id")), None)
        if err:
            active = planner.active_from_error(err, _pair(item))
            active.pop("model_note", None)
            return active
    except Exception as exc:  # noqa: BLE001
        logger.warning("dt_repair: original error unavailable for item %s: %s", item["id"], exc)
    return item.get("active") or {}


def _render_hint(db, item: dict, ctx: dict, level: int) -> tuple[dict, dict]:
    """-> (hint object, event fields) for one rung."""
    active = item.get("active") or {}
    if level == hints.RUNG_WHERE:
        return {"type": "where", "text": None, "lang": None}, {"hint_source": hints.SOURCE_GRADER_SPAN}
    if level == hints.RUNG_KIND:
        text, lang, source, tid = hints.render_kind(active.get("subtype") or item.get("subtype") or "",
                                                    ctx["l1"], _taxonomy(db))
        return {"type": "kind", "text": text, "lang": lang}, {"hint_source": source, "hint_template_id": tid}
    current = _current_text(item, ctx)
    text, lang, source, tid, blocked = hints.render_clue(
        active.get("subtype") or item.get("subtype") or "", ctx["l1"],
        learner_form=active.get("form") or "", current_text=current,
        corrected_form=active.get("corrected_form") or "", l2_code=ctx["l2"],
        correction_source=active.get("correction_source"), reference_sentence=ctx["reference"],
        learner_sentence=current)
    extra = {"hint_source": source, "hint_template_id": tid}
    if blocked:
        extra["result_detail"] = {"leak_blocked": True}
    return {"type": "clue", "text": text, "lang": lang}, extra


def next_hint(db, user_id: str, item_id: int, body: dict) -> dict:
    item = _owned_item(db, user_id, item_id)
    surface = _surface(body)
    expected = body.get("expected_level")
    if isinstance(expected, bool) or not isinstance(expected, int):
        raise RepairError(400, "BAD_REQUEST", "expected_level must be an integer")
    _require_open(db, item, surface)
    ctx = _ctx(db, item)
    rungs = _rungs(item)
    level = int(item.get("hint_level") or 0)
    if level in rungs and expected <= level:
        hint, _ = _render_hint(db, item, ctx, level)
        return _hint_response(item, ctx, rungs, level, hint)
    nxt = next((r for r in rungs if r > level), None)
    if nxt is None:
        raise RepairError(409, "NO_MORE_HINTS", "no more hints; show the answer")
    item["hint_level"] = nxt
    hint, extra = _render_hint(db, item, ctx, nxt)
    fields = {"hint_level": nxt}
    if surface == PASS:
        fields["max_hint_level"] = max(int(item.get("max_hint_level") or 0), nxt)
    item.update(fields)
    store.update_item(db, item["id"], fields)
    _event(db, item, surface, "hint_shown", body, **extra)
    return _hint_response(item, ctx, rungs, nxt, hint)


def _hint_response(item, ctx, rungs, level, hint) -> dict:
    return {
        "item_id": item["id"],
        "hint_level": level,
        "hint_number": rungs.index(level) + 1,
        "hint_total": len(rungs),
        "hint": hint,
        "where": _where(item, ctx),
        "next": "hint" if any(r > level for r in rungs) else "answer",
    }


def _back_later(item: dict, surface: str, closed: bool) -> Optional[bool]:
    """Daily practice: does the item come back after the sitting this call closed (the
    summary's "Back in practice later")? None on the repair pass (finish counts that) and
    while the sitting is open."""
    if surface != DAILY or not closed:
        return None
    return item.get("queue_status") == "due"


def _check_response(db, item, ctx, surface, result, *, reason=None, closed=False, outcome=None,
                    auto_reveal=False, answer=None) -> dict:
    where = kind = None
    if result == classify.STILL and not closed:
        where = _where(item, ctx)
        kind = _issue_kind(db, item, ctx)
    return {
        "item_id": item["id"], "result": result, "reason": reason,
        "checks_used": int(item.get("checks_used") or 0), "check_cap": _cap(surface),
        "hints_used": _hints_used(item, surface), "where": where, "kind": kind, "closed": closed,
        "outcome": outcome, "auto_reveal": auto_reveal, "answer": answer,
        "back_later": _back_later(item, surface, closed),
        "attempts": _attempts(db, item, ctx) if closed else None,
    }


def _validate_text(value, original: str) -> str:
    if not isinstance(value, str):
        raise RepairError(400, "BAD_REQUEST", "text must be a string")
    text = normalize_text(value)
    if not text:
        raise RepairError(400, "BAD_REQUEST", "text must not be empty")
    if len(text) > settings.DT_REPAIR_TEXT_MAX_CHARS or len(text) > 2 * len(original) + 40:
        raise RepairError(400, "TEXT_TOO_LONG", "text is too long")
    return text


def _uuid(value, field: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (TypeError, ValueError, AttributeError):
        raise RepairError(400, "BAD_REQUEST", f"{field} must be a uuid") from None


def _item_closed_for(item: dict, surface: str) -> bool:
    return _pass_closed(item) if surface == PASS else not item.get("sitting_open")


def _closed_outcome(db, item: dict, surface: str) -> Optional[str]:
    return item.get("outcome") if surface == PASS else _daily_last_outcome(db, item)


def _closed_state(db, item: dict, surface: str) -> tuple:
    """``(outcome, answer_reason)`` of the episode that closed the item. The repair pass
    keeps both on the item; a daily sitting keeps them only in its ``episode_closed``
    event (``o`` / ``a``). ``(None, None)`` when there is no closed episode."""
    if surface == PASS:
        return item.get("outcome"), item.get("answer_reason")
    try:
        ev = store.last_episode_event(db, item["id"])
    except Exception:  # noqa: BLE001
        return None, None
    if not ev or int(ev.get("sitting") or 0) <= 0:
        return None, None
    detail = ev.get("result_detail") or {}
    return detail.get("o"), detail.get("a")


def check(db, user_id: str, item_id: int, body: dict) -> dict:
    item = _owned_item(db, user_id, item_id)
    surface = _surface(body)
    ccid = _uuid(body.get("client_check_id"), "client_check_id")
    prior = store.get_check_event(db, item_id, ccid)
    if prior:
        return _replay(db, item, prior, surface)
    ctx = _ctx(db, item)
    text = _validate_text(body.get("text"), ctx["learner"])
    _require_open(db, item, surface)
    now = _now()
    until = now + timedelta(seconds=settings.DT_REPAIR_CHECK_LOCK_S)
    if not store.acquire_check_lock(db, item_id, _iso(now), _iso(until)):
        raise RepairError(409, "CHECK_IN_PROGRESS", "a check is already running for this sentence")
    try:
        return _do_check(db, item, ctx, surface, text, ccid, body)
    except store.DuplicateCheck:
        prior = store.get_check_event(db, item_id, ccid)
        if prior:
            return _replay(db, store.get_item(db, item_id) or item, prior, surface)
        raise
    finally:
        try:
            store.release_check_lock(db, item_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("dt_repair: releasing the check lock of item %s failed: %s", item_id, exc)


def _record_failure(db, item: dict, ctx: dict, rc: dict) -> None:
    """Keep why a re-check failed (a ``dt_grading_call`` row under the item's
    submission). Best-effort: it never changes what the learner gets."""
    try:
        store.insert_grading_call(
            db, recheck.failure_row(rc, submission_id=item["submission_id"], l2_code=ctx["l2"]))
    except Exception as exc:  # noqa: BLE001
        logger.warning("dt_repair: storing the failure of item %s's re-check failed: %s (%s)",
                       item.get("id"), exc, rc.get("error"))


def _source_text(db, ctx: dict) -> Optional[str]:
    """What the learner translated from, for the re-check: their sentence, else the whole
    passage they were shown."""
    prompt, whole = _prompt_for(db, ctx)
    return prompt or whole


def _do_check(db, item, ctx, surface, text, ccid, body) -> dict:
    current = _current_text(item, ctx)
    if normalize_text(text) == normalize_text(current):
        return _check_response(db, item, ctx, surface, "unchanged")

    cap = _cap(surface)
    if (int(item.get("calls_used") or 0) >= settings.DT_REPAIR_MAX_CALLS_PER_SITTING
            or not budget.recheck_allowed(db, item["user_id"])):
        item["hint_level"] = 4
        _close(db, item, ctx, surface, "answer_shown", answer_reason="budget", body=body,
               event_kind="answer_shown",
               extra={"text": text, "client_check_id": ccid, "result_detail": {"a": "budget"}})
        return _check_response(db, item, ctx, surface, "budget_exhausted", closed=True,
                               outcome="answer_shown",
                               answer=_answer(db, item, ctx, "compare", with_attempt=True))

    fields: dict = {}
    if body.get("first_edit_ms") is not None and item.get("first_edit_ms") is None:
        first_edit = _opt_ms(body.get("first_edit_ms"))
        if first_edit is not None:
            fields["first_edit_ms"] = item["first_edit_ms"] = first_edit

    active = item.get("active") or {}
    if _normalize_l2(text, ctx["l2"]) == _normalize_l2(ctx["reference"], ctx["l2"]):
        outcome_cls = {"result": classify.FIXED, "reason": None, "active": active,
                       "detail": {"r": None, "e": [], "t0": True}}
        call_fields = {"latency_ms": 0}
    else:
        rc = recheck.recheck_sentence(
            db, reference_sentence=ctx["reference"], revised_sentence=text, l2_code=ctx["l2"],
            l1_code=ctx["l1"], l2_language_id=ctx["l2_id"], l1_language_id=ctx["l1_id"],
            source_text=_source_text(db, ctx))
        item["calls_used"] = int(item.get("calls_used") or 0) + 1
        fields["calls_used"] = item["calls_used"]
        call_fields = {
            "latency_ms": rc.get("latency_ms"), "tokens_in": (rc.get("tokens") or {}).get("in"),
            "tokens_out": (rc.get("tokens") or {}).get("out"), "cost_usd": rc.get("cost_usd"),
            "model_slug": rc.get("model"), "prompt_version": rc.get("prompt_version"),
        }
        if rc.get("status") != recheck.STATUS_OK:
            reason = "timeout" if rc.get("status") == recheck.STATUS_TIMEOUT else "call_failed"
            _record_failure(db, item, ctx, rc)
            store.update_item(db, item["id"], fields)
            _event(db, item, surface, "revision_checked", body, text=text, result="error",
                   client_check_id=ccid, result_detail={"r": reason, "s": rc.get("status")}, **call_fields)
            return _check_response(db, item, ctx, surface, "error", reason=reason)
        outcome_cls = classify.classify(active, text, ctx["reference"], rc.get("errors") or [], ctx["l2"])

    result = outcome_cls["result"]
    new_active = {k: v for k, v in (outcome_cls["active"] or {}).items() if k != "model_note"}
    item["last_text"] = text
    item["active"] = new_active
    item["n_checks"] = int(item.get("n_checks") or 0) + 1
    if result == classify.STILL:
        item["checks_used"] = int(item.get("checks_used") or 0) + 1
    fields.update(last_text=text, active=new_active, n_checks=item["n_checks"],
                  checks_used=int(item.get("checks_used") or 0))
    _event(db, item, surface, "revision_checked", body, text=text, result=result, client_check_id=ccid,
           result_detail=outcome_cls["detail"], **call_fields)
    store.update_item(db, item["id"], fields)

    unsure = item.get("step_kind") == "unsure"
    if result == classify.FIXED:
        outcome = "unsure_revised" if unsure else "self_repaired"
        _close(db, item, ctx, surface, outcome, body=body)
        return _check_response(db, item, ctx, surface, result, closed=True, outcome=outcome)
    if result == classify.NO_ISSUE:
        outcome = "unsure_revised" if unsure else "repaired_alternative"
        _close(db, item, ctx, surface, outcome, body=body)
        return _check_response(db, item, ctx, surface, result, closed=True, outcome=outcome,
                               answer=_answer(db, item, ctx, _heading(outcome)))
    if int(item.get("checks_used") or 0) >= cap:
        _close(db, item, ctx, surface, "answer_shown", answer_reason="auto_cap", body=body,
               event_kind="answer_shown", extra={"result_detail": {"a": "auto_cap"}})
        answer = _answer(db, item, ctx, "compare", with_attempt=True)
        resp = _check_response(db, item, ctx, surface, result, reason=outcome_cls["reason"], closed=True,
                               outcome="answer_shown", auto_reveal=True, answer=answer)
        resp["drill"] = _drill_for_close(db, item, ctx, "answer_shown", "auto_cap", answer)
        return resp
    return _check_response(db, item, ctx, surface, result, reason=outcome_cls["reason"])


def _replay(db, item: dict, event: dict, surface: str) -> dict:
    """The stored result of an already-processed client_check_id; no new call."""
    ctx = _ctx(db, item)
    closed = _item_closed_for(item, surface)
    outcome = _closed_outcome(db, item, surface) if closed else None
    if event.get("kind") == "answer_shown":
        return _check_response(db, item, ctx, surface, "budget_exhausted", closed=True,
                               outcome="answer_shown",
                               answer=_answer(db, item, ctx, "compare", with_attempt=True))
    result = event.get("result") or "error"
    detail = event.get("result_detail") or {}
    if result == "error":
        return _check_response(db, item, ctx, surface, "error", reason=detail.get("r") or "call_failed")
    auto = (closed and result == classify.STILL and outcome == "answer_shown")
    answer = None
    if closed and (result == classify.NO_ISSUE or auto):
        answer = _answer(db, item, ctx, _heading(outcome), with_attempt=_attempt_shown(outcome))
    resp = _check_response(db, item, ctx, surface, result, reason=detail.get("r"), closed=closed,
                           outcome=outcome, auto_reveal=auto, answer=answer)
    if auto and _closed_state(db, item, surface)[1] == "auto_cap":
        resp["drill"] = _drill_for_close(db, item, ctx, outcome, "auto_cap", answer)
    return resp


def reveal(db, user_id: str, item_id: int, body: dict) -> dict:
    item = _owned_item(db, user_id, item_id)
    surface = _surface(body)
    reason = body.get("reason")
    if reason not in ("asked", "grader_failed", "direct"):
        raise RepairError(400, "BAD_REQUEST", "reason must be asked, grader_failed or direct")
    ctx = _ctx(db, item)
    if _item_closed_for(item, surface):
        outcome, closed_reason = _closed_state(db, item, surface)
        if outcome is None:
            raise RepairError(409, "NOT_OPENED", "open the item first")
        answer = _answer(db, item, ctx, _heading(outcome), with_attempt=_attempt_shown(outcome))
        return {"item_id": item["id"], "closed": True, "outcome": outcome, "answer": answer,
                "back_later": _back_later(item, surface, True),
                "drill": _drill_for_close(db, item, ctx, outcome, closed_reason, answer),
                "attempts": _attempts(db, item, ctx)}
    _require_open(db, item, surface)
    outcome = "shown_directly" if reason == "direct" else "answer_shown"
    _close(db, item, ctx, surface, outcome, answer_reason=reason, body=body, event_kind="answer_shown",
           extra={"result_detail": {"a": reason}})
    answer = _answer(db, item, ctx, "compare", with_attempt=True)
    return {"item_id": item["id"], "closed": True, "outcome": outcome, "answer": answer,
            "back_later": _back_later(item, surface, True),
            "drill": _drill_for_close(db, item, ctx, outcome, reason, answer),
            "attempts": _attempts(db, item, ctx)}


# ---------------------------------------------------------------------------
# Lock-in drill after "Show answer" (tech 18)
# ---------------------------------------------------------------------------

TRIGGER_LOW_GRADE = "low_grade"
DRILL_ENDED = ("completed", "full_failed", "full_unchecked", "abandoned")
DRILL_EVENT_RESULTS = ("fixed", "no_issue_found", "still_flagged", "error")  # dt_repair_event.result CHECK
DRILL_TEXT_MAX = 400


def _severity_weights(db) -> Optional[dict]:
    """The grading rubric's ``severity_weights`` (minor / major / critical), read through
    the accessor the grader uses (``grader_cascade.get_active_rubric`` validated by
    ``scoring.scoring_params``). None when the rubric cannot be read: a sentence is then
    not treated as low-graded (never a guessed weight)."""
    try:
        from services.dual_translation import grader_cascade, scoring
        return dict(scoring.scoring_params(grader_cascade.get_active_rubric(db))["severity_weights"])
    except Exception as exc:  # noqa: BLE001
        logger.warning("dt_repair: severity weights unavailable, no low-grade drill: %s", exc)
        return None


def _drill_trigger(db, item: dict, outcome: Optional[str], reason: Optional[str]) -> Optional[str]:
    """18.1: why this closed item gets a drill (``asked`` | ``auto_cap`` | ``low_grade``), or
    None. Pure decision from the closed state; reads the sentence's error rows only for the
    low-grade rule."""
    if outcome not in ("answer_shown", "shown_directly") or item.get("step_kind") == "unsure":
        return None
    if reason in ("asked", "auto_cap"):
        return reason
    if reason == "direct":
        weights = _severity_weights(db)
        if weights and drill.is_low_graded(_sentence_rows(db, item, what="the drill"), weights,
                                           settings.DT_REPAIR_UNSURE_CONFIDENCE_MAX,
                                           settings.DT_REPAIR_DRILL_LOW_PENALTY):
            return TRIGGER_LOW_GRADE
    return None


def _build_drill(db, item: dict, ctx: dict, trigger: str, answer: dict) -> Optional[dict]:
    """The 18.1 ``drill`` object. None when there is nothing to practise (blank answer
    sentence or no word-like unit in it)."""
    text = answer.get("answer_sentence") or ""
    marks = answer.get("answer_marks") or []
    rounds = drill.plan_rounds(text, marks, ctx.get("l2"), item["id"], int(item.get("sitting") or 0),
                               shares=settings.DT_REPAIR_DRILL_GAP_SHARES)
    if not text.strip() or not rounds:
        return None
    try:
        prompt = (_prompt_for(db, ctx)[0] or "").strip() or None
    except Exception as exc:  # noqa: BLE001 - without a prompt the full phase is a recall
        logger.warning("dt_repair: drill prompt unavailable for item %s: %s", item["id"], exc)
        prompt = None
    return {
        "trigger": trigger,
        "copies": settings.DT_REPAIR_DRILL_COPIES,
        "copy_text": text,
        "copy_marks": marks,
        "rounds": rounds,
        "full": "retranslate" if prompt else "recall",
        "prompt_l1": prompt,
        "full_checks": settings.DT_REPAIR_DRILL_FULL_CHECKS,
        "gap_misses": settings.DT_REPAIR_DRILL_GAP_MISSES,
    }


def _drill_for_close(db, item: dict, ctx: dict, outcome: Optional[str], reason: Optional[str],
                     answer: dict) -> Optional[dict]:
    """``drill`` for an answer response: the object, or None (today's screen). Reads only;
    never changes the item, and never fails the reveal."""
    try:
        trigger = _drill_trigger(db, item, outcome, reason)
        return _build_drill(db, item, ctx, trigger, answer) if trigger else None
    except Exception as exc:  # noqa: BLE001
        logger.warning("dt_repair: drill for item %s not built: %s", item.get("id"), exc, exc_info=True)
        return None


def _drill_target(db, item: dict, surface: str) -> str:
    """The trigger of an item that is closed with the answer shown and qualifies for a drill;
    else 409 NO_DRILL. The pass surface is refused while a daily sitting is open on the item: the
    drill belongs to the surface that showed the answer."""
    if surface == PASS and item.get("sitting_open"):
        raise RepairError(409, "NO_DRILL", "this sentence has no drill")
    if _item_closed_for(item, surface):
        outcome, reason = _closed_state(db, item, surface)
        trigger = _drill_trigger(db, item, outcome, reason)
        if trigger:
            return trigger
    raise RepairError(409, "NO_DRILL", "this sentence has no drill")


def _drill_state(item: dict) -> dict:
    """The drill's model-call counter (``calls``) and consecutive ``errors``. The item has no
    column for it and a drill check writes no event row, so it rides in ``active["drill"]``:
    ``active`` is not read once the sitting is closed and is replaced when a daily sitting
    opens, which starts the next drill from zero."""
    raw = (item.get("active") or {}).get("drill")
    raw = raw if isinstance(raw, dict) else {}
    return {"calls": int(raw.get("calls") or 0), "errors": int(raw.get("errors") or 0)}


def _save_drill_state(db, item: dict, state: dict) -> None:
    active = dict(item.get("active") or {})
    active["drill"] = state
    item["active"] = active
    store.update_item(db, item["id"], {"active": active})


def _drill_check_response(item: dict, result: str, state: dict, *, where=None, over=False, answer=None) -> dict:
    return {"item_id": item["id"], "result": result, "full_checks_used": state["calls"],
            "full_checks": settings.DT_REPAIR_DRILL_FULL_CHECKS, "where": where,
            "drill_over": over, "answer": answer}


def drill_check(db, user_id: str, item_id: int, body: dict) -> dict:
    """18.4: re-check the full re-translation of a drill. No event row, no change to the
    item's outcome, queue or schedule; at most ``DT_REPAIR_DRILL_FULL_CHECKS`` model calls."""
    item = _owned_item(db, user_id, item_id)
    surface = _surface(body)
    ctx = _ctx(db, item)
    text = _validate_text(body.get("text"), ctx["learner"])
    _drill_target(db, item, surface)
    now = _now()
    until = now + timedelta(seconds=settings.DT_REPAIR_CHECK_LOCK_S)
    if not store.acquire_check_lock(db, item_id, _iso(now), _iso(until)):
        raise RepairError(409, "CHECK_IN_PROGRESS", "a check is already running for this sentence")
    try:
        item = store.get_item(db, item_id) or item  # the counter is read under the lock
        return _do_drill_check(db, item, ctx, surface, text)
    finally:
        try:
            store.release_check_lock(db, item_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("dt_repair: releasing the check lock of item %s failed: %s", item_id, exc)


def _do_drill_check(db, item: dict, ctx: dict, surface: str, text: str) -> dict:
    state = _drill_state(item)
    cap = settings.DT_REPAIR_DRILL_FULL_CHECKS
    if normalize_text(text) == normalize_text(ctx["learner"]):
        return _drill_check_response(item, "unchanged", state)
    if _normalize_l2(text, ctx["l2"]) == _normalize_l2(ctx["reference"], ctx["l2"]):
        return _drill_check_response(item, classify.FIXED, state, over=True)
    if state["calls"] >= cap or not budget.recheck_allowed(db, item["user_id"]):
        return _drill_check_response(item, "budget_exhausted", state, over=True,
                                     answer=_answer(db, item, ctx, "compare"))

    rc = recheck.recheck_sentence(
        db, reference_sentence=ctx["reference"], revised_sentence=text, l2_code=ctx["l2"],
        l1_code=ctx["l1"], l2_language_id=ctx["l2_id"], l1_language_id=ctx["l1_id"],
        source_text=_source_text(db, ctx))
    state["calls"] += 1
    if rc.get("status") != recheck.STATUS_OK:
        state["errors"] += 1
        _record_failure(db, item, ctx, rc)
        _save_drill_state(db, item, state)
        return _drill_check_response(item, "error", state, over=state["errors"] >= 2 or state["calls"] >= cap)
    state["errors"] = 0
    outcome_cls = classify.classify(_original_active(db, item), text, ctx["reference"],
                                    rc.get("errors") or [], ctx["l2"])
    _save_drill_state(db, item, state)
    result = outcome_cls["result"]
    if result != classify.STILL:
        return _drill_check_response(item, result, state, over=True)
    over = state["calls"] >= cap
    return _drill_check_response(
        item, result, state, over=over,
        where=classify.where_for(outcome_cls["active"], text),
        answer=_answer(db, item, ctx, "compare") if over else None)


def _count(value, high: int) -> int:
    """A client count (an int, or a list whose length is the count) clamped to 0..high."""
    if isinstance(value, (list, tuple)):
        value = len(value)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    return int(max(0, min(high, value)))


def _short_word(value, limit: int = 24) -> Optional[str]:
    if not isinstance(value, str) or not re.fullmatch(r"[a-z_]{1,%d}" % limit, value):
        return None
    return value


def _finish_detail(body: dict, trigger: str) -> tuple:
    """-> ``(result_detail, event result, text)`` of a ``drill_finished`` row, every client
    value clamped (a drill result is a record, never a reason to refuse the learner)."""
    rounds = []
    for r in (body.get("rounds") if isinstance(body.get("rounds"), list) else [])[:6]:
        if isinstance(r, dict):
            rounds.append({"round": _count(r.get("round"), 3), "gaps": _count(r.get("gaps"), 50),
                           "misses": _count(r.get("misses"), 50), "shown": _count(r.get("shown"), 50),
                           "repeated": r.get("repeated") is True})
    full_in = body.get("full") if isinstance(body.get("full"), dict) else {}
    full = {"mode": full_in.get("mode") if full_in.get("mode") in ("retranslate", "recall") else None,
            "checks": _count(full_in.get("checks"), 10), "result": _short_word(full_in.get("result"))}
    raw_text = full_in.get("text") if isinstance(full_in.get("text"), str) else body.get("text")
    text = normalize_text(raw_text)[:DRILL_TEXT_MAX] if isinstance(raw_text, str) else ""
    active_ms = _opt_ms(body.get("active_ms"))
    detail = {"trigger": trigger, "ended": body["ended"], "copies_done": _count(body.get("copies_done"), 100),
              "copy_misses": _count(body.get("copy_misses"), 1000), "rounds": rounds, "full": full,
              "active_ms": active_ms}
    return detail, (full["result"] if full["result"] in DRILL_EVENT_RESULTS else None), (text or None)


def drill_finish(db, user_id: str, item_id: int, body: dict) -> dict:
    """18.5: record how a drill ended, as one ``drill_finished`` event (idempotent on
    ``client_check_id``). Changes nothing else. A database without
    ``migrations/dt_repair_drill_event.sql`` rejects the kind: that is answered as success
    with nothing written (``recorded: false``), logged once."""
    item = _owned_item(db, user_id, item_id)
    surface = _surface(body)
    ccid = _uuid(body.get("client_check_id"), "client_check_id")
    if body.get("ended") not in DRILL_ENDED:
        raise RepairError(400, "BAD_REQUEST", "ended must be one of " + ", ".join(DRILL_ENDED))
    if store.get_check_event(db, item_id, ccid):
        return {"item_id": item["id"], "recorded": True}
    trigger = _drill_target(db, item, surface)
    try:
        if store.get_drill_event(db, item["id"], int(item.get("sitting") or 0)):
            return {"item_id": item["id"], "recorded": True}  # one row per drill, whatever the key
    except Exception as exc:  # noqa: BLE001 - recording a drill never fails the learner
        logger.warning("dt_repair: drill_finished lookup for item %s failed: %s", item["id"], exc)
    detail, result, text = _finish_detail(body, trigger)
    row = {"item_id": item["id"], "user_id": item["user_id"], "surface": surface,
           "sitting": int(item.get("sitting") or 0), "kind": "drill_finished", "hint_level": 4,
           "client_check_id": ccid, "result_detail": detail}
    if result:
        row["result"] = result
    if text:
        row["text"] = text
    try:
        store.insert_event(db, row)
    except store.DuplicateCheck:
        pass  # a retry of the same finish
    except Exception as exc:  # noqa: BLE001 - recording a drill never fails the learner
        if store.is_unknown_kind_error(exc):
            store.note_unknown_kind(exc)
        else:
            logger.warning("dt_repair: drill_finished for item %s not recorded: %s", item["id"], exc)
        return {"item_id": item["id"], "recorded": False}
    return {"item_id": item["id"], "recorded": True}


def dispute(db, user_id: str, item_id: int, body: dict) -> dict:
    item = _owned_item(db, user_id, item_id)
    surface = _surface(body)
    ctx = _ctx(db, item)
    if _item_closed_for(item, surface):
        outcome = _closed_outcome(db, item, surface)
        if outcome is None:
            raise RepairError(409, "NOT_OPENED", "open the item first")
        answer = (None if outcome == "unsure_dismissed"
                  else _answer(db, item, ctx, _heading(outcome),
                               with_attempt=_attempt_shown(outcome)))
        return {"item_id": item["id"], "closed": True, "outcome": outcome, "answer": answer,
                "back_later": _back_later(item, surface, True), "attempts": _attempts(db, item, ctx)}
    _require_open(db, item, surface)
    if item.get("step_kind") == "unsure":
        _close(db, item, ctx, surface, "unsure_dismissed", body=body, event_kind="kept")
        return {"item_id": item["id"], "closed": True, "outcome": "unsure_dismissed", "answer": None,
                "back_later": _back_later(item, surface, True), "attempts": _attempts(db, item, ctx)}
    _close(db, item, ctx, surface, "disputed", body=body, event_kind="disputed")
    return {"item_id": item["id"], "closed": True, "outcome": "disputed",
            "answer": _answer(db, item, ctx, "disputed", with_attempt=True),
            "back_later": _back_later(item, surface, True), "attempts": _attempts(db, item, ctx)}


def skip(db, user_id: str, item_id: int, body: dict) -> dict:
    item = _owned_item(db, user_id, item_id)
    surface = _surface(body)
    if surface != DAILY:
        raise RepairError(400, "BAD_REQUEST", "repair_pass items are skipped by finishing the session")
    if item.get("sitting_open"):
        ctx = _ctx(db, item)
        _close(db, item, ctx, DAILY, "skipped", body=body, event_kind="skipped")
    return {"item_id": item["id"], "closed": True, "outcome": "skipped", "answer": None,
            "back_later": _back_later(item, DAILY, True)}


def _finish_session(db, session: dict, *, status: str, closed_early, body: dict) -> list:
    items = store.get_items(db, session["id"])
    sub = store.get_submission(db, session["submission_id"]) or {}
    passage = store.get_passage(db, sub.get("passage_id")) if sub else None
    for item in items:
        if _pass_closed(item):
            continue
        outcome = "unsure_skipped" if item.get("step_kind") == "unsure" else "skipped"
        ctx = {"learner": "", "reference": "", "l1": None, "l2": None}
        if passage:
            ctx["learner"] = (sub.get("reproduction") or "")[item["repro_start"]:item["repro_end"]]
        _close(db, item, ctx, PASS, outcome, body={}, event_kind="skipped")
    now = _now()
    created = scheduling._ts(session.get("created_at"))
    total_ms = int((now - created).total_seconds() * 1000) if created else None
    fields = {"status": status, "finished_at": _iso(now), "total_ms": total_ms,
              "closed_early": closed_early}
    store.update_session(db, session["id"], fields)
    session.update(fields)
    if status == "finished":
        seconds = min(settings.DT_REPAIR_PASS_CREDIT_MAX_S, _seconds((body or {}).get("active_ms")))
        if seconds > 0:
            _credit(db, session["user_id"], session["l2_language_id"], seconds,
                    "dt_repair_session", session["id"])
    return items


def finish(db, user_id: str, session_id: int, body: dict) -> dict:
    session = _owned_session(db, user_id, session_id)
    closed_early = body.get("closed_early")
    if not isinstance(closed_early, bool):
        raise RepairError(400, "BAD_REQUEST", "closed_early must be a boolean")
    if session.get("status") == "open":
        items = _finish_session(db, session, status="finished", closed_early=closed_early, body=body)
    else:
        items = store.get_items(db, session["id"])
    return {"session_id": session["id"], "session_status": session.get("status"),
            "summary": summary(items), "result_available": True}


def full_result(db, user_id: str, submission_id: int) -> dict:
    _owned_submission(db, user_id, submission_id)
    session = store.get_session_by_submission(db, submission_id)
    if session and session.get("status") == "open":
        if _is_stale(session, _now()):
            _finish_session(db, session, status="abandoned", closed_early=None, body={})
        else:
            raise RepairError(409, "REPAIR_IN_PROGRESS", "finish the repair session first")
    from routes.dual_translation import _cached_grade  # lazy: avoids an import cycle at load
    contract = _cached_grade(db, submission_id)
    if contract is None:
        raise RepairError(404, "NOT_FOUND", "this submission has no grade")
    return contract


def _due_items(db, user_id: str, language_id: int, *, write: bool,
               today: Optional[str] = None, ahead: bool = False) -> list:
    """``today``: the learner's ISO date when the caller already has it (a
    pool thread cannot reach the per-request plan cache, so reading it again
    here cost the daily session one more round trip).

    ``ahead``: after the due items, the queued items that are not due yet
    (``_upcoming_items``), soonest first."""
    now = _now()
    local_today = date.fromisoformat(today) if today else _local_today(db, user_id, language_id)
    if write:
        try:
            store.expire_items(db, user_id, language_id, _iso(now))
        except Exception as exc:  # noqa: BLE001
            logger.warning("dt_repair: expiring items failed: %s", exc)
    open_subs = {s["submission_id"] for s in store.open_sessions(db, user_id)}
    candidates = [r for r in store.due_candidates(db, user_id, language_id)
                  if r.get("submission_id") not in open_subs]
    rows = [r for r in candidates if scheduling.is_due(r, local_today, now) or r.get("sitting_open")]
    rows.sort(key=scheduling.due_order_key)
    if ahead:
        taken = {r["id"] for r in rows}
        rows += _upcoming_items([r for r in candidates if r["id"] not in taken], now)
    return rows


def _upcoming_items(candidates: list, now: datetime) -> list:
    """Queued items that are not due yet and may be reviewed early: not expired,
    and not practised within ``DT_REPAIR_AHEAD_COOLDOWN_HOURS``. Soonest first."""
    cooldown = timedelta(hours=settings.DT_REPAIR_AHEAD_COOLDOWN_HOURS)
    out = []
    for r in candidates:
        if r.get("queue_status") != "due":
            continue
        try:
            expires = scheduling._ts(r.get("expires_at"))
            practised = scheduling._ts(r.get("last_practiced_at"))
        except (TypeError, ValueError):
            continue
        if expires is not None and expires <= now:
            continue
        if practised is not None and now - practised < cooldown:
            continue
        out.append(r)
    out.sort(key=lambda r: (str(r.get("due_on") or ""), scheduling.due_order_key(r)))
    return out


def practice_due(db, user_id: str, language_id: int, ahead: bool = False) -> dict:
    """One batch (``DT_REPAIR_DAILY_ITEMS``) of practice items. With ``ahead`` the
    batch continues past what is due: queued items that are not due yet are
    pulled forward to now (due date and embargo) so they open like any due item."""
    finish_stale(db, user_id)
    rows = _due_items(db, user_id, language_id, write=True, ahead=ahead)
    batch = rows[:settings.DT_REPAIR_DAILY_ITEMS]
    if ahead:
        now = _now()
        local_today = _local_today(db, user_id, language_id)
        early = [i for i in batch if not i.get("sitting_open") and not scheduling.is_due(i, local_today, now)]
        if early:
            fields = {"due_on": local_today.isoformat(), "not_before": _iso(now)}
            store.update_items(db, [i["id"] for i in early], fields)
            for item in early:
                item.update(fields)
    items = []
    loaded = _Loaded(db, batch)
    for position, item in enumerate(batch):
        ctx = _ctx(db, item, loaded)
        view = dict(item)
        if not item.get("sitting_open"):
            rungs = _rungs(item)
            view.update(hint_level=1 if 1 in rungs else 0, checks_used=0, last_text=None,
                        active=_original_active(db, item, loaded))
        prompt, whole = _prompt_for(db, ctx, loaded)
        items.append(_step(view, ctx, surface=DAILY, prompt_l1=prompt,
                           position=position, state="open", prompt_l1_passage=whole,
                           from_date=_local_date_of(db, user_id, language_id,
                                                    ctx["submission"].get("created_at")),
                           **_mistake_if_retranslate(db, item, ctx, prompt, loaded)))
    return {"total_due": len(rows), "items": items}


def practice_summary(db, user_id: str, language_id: int) -> dict:
    """Read-only counts for the Dual Translation page's entry choice: ``due`` now,
    and ``more`` queued items that could be reviewed early. Writes nothing."""
    rows = _due_items(db, user_id, language_id, write=False, ahead=True)
    now = _now()
    local_today = _local_today(db, user_id, language_id)
    due = sum(1 for r in rows if r.get("sitting_open") or scheduling.is_due(r, local_today, now))
    return {"due": due, "more": len(rows) - due}


def count_due(db, user_id: str, language_id: int, today: Optional[str] = None) -> int:
    """Due items for the daily-session block (read-only)."""
    if not store.tables_available():
        return 0
    try:
        return len(_due_items(db, user_id, language_id, write=False, today=today))
    except Exception as exc:  # noqa: BLE001
        if store.is_missing_table_error(exc):
            store.note_missing_tables(exc)
            return 0
        raise
