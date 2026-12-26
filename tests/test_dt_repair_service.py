"""Guided-repair service orchestration (tech 3.3, 4, 7) against an in-memory
store. ``store`` functions, the clock, the learner day, the language codes, the
budget and ``recheck.recheck_sentence`` are monkeypatched; nothing touches a DB
or the network.

``FakeStore`` / ``scenario`` are reused by the route and submit-hook tests.
"""

import copy
import itertools
import json
from datetime import datetime, timedelta, timezone

import pytest

from services.dual_translation import atomic_save
from services.dual_translation.repair import budget, hooks, recheck, service, settings, store
from services.dual_translation.repair import sentences as repair_sentences
from services.dual_translation.sentence_refs import LANG_CODE

USER = "test-user-id-123"
OTHER = "someone-else"
GOLD = ("It's a great way to learn by doing. Arduino is a powerful tool. "
        "You can make many things with it. This arm is one idea.")
REPRO = ("It's a sick way to learn by doing. Arduino is a powerful tool. "
         "You can make many things without it. This arm is one idea.")
L1_SENTENCES = ["这是一个在实践中学习的好方法。", "Arduino 是强大的工具。", "你可以用它做很多东西。", "这个机械臂只是一个想法。"]
L1_TEXT = "".join(L1_SENTENCES)
SOURCE_TEST = "00000000-0000-0000-0000-0000000000a9"
NOTE = "“sick” 是俚语，这里应该用 “great”。"
EXPLANATION_2 = "Meaning reversed: “without it” → “with it”."


def _span(text, form):
    i = text.index(form)
    return [i, i + len(form)]


def error_rows():
    return [
        {"id": 101, "sentence_index": 0, "span_reproduction": _span(REPRO, "sick"),
         "span_reference": _span(GOLD, "great"), "subtype": "register", "severity": "major",
         "confidence": 0.9, "confidence_label": "high", "span_source": "exact",
         "correction_source": "model_quote", "learner_form": "sick", "corrected_form": "great",
         "explanation": "Register: “sick” → “great”.", "model_note": NOTE, "explanation_source": "model"},
        {"id": 102, "sentence_index": 2, "span_reproduction": _span(REPRO, "without it"),
         "span_reference": _span(GOLD, "with it"), "subtype": "meaning_inversion", "severity": "critical",
         "confidence": 0.9, "confidence_label": "high", "span_source": "exact",
         "correction_source": "model_quote", "learner_form": "without it", "corrected_form": "with it",
         "explanation": EXPLANATION_2, "model_note": None, "explanation_source": "template"},
    ]


def contract_for(rows):
    return {
        "scores": {"accuracy": 3, "fidelity": 2, "understandability": 3}, "overall_band": 3,
        "diff": [{"op": "replace", "correct": "great", "user": "sick"}],
        "errors": [{k: v for k, v in r.items() if k != "id"} for r in rows],
        "highlights": [], "provisional": False,
        "grader_trace": {"tier": "single_call", "tokens": {"in": 2000, "out": 90},
                         "single_call": {"used": True, "prompt_version": "v2"}},
    }


# Strings that must never be in a response before the reveal of that sentence.
SECRETS = ["It's a great way to learn by doing.", "You can make many things with it.",
           "great", "with it", NOTE, EXPLANATION_2, "Register: “sick”"]


class FakeStore:
    def __init__(self):
        self.submissions = {9001: {"id": 9001, "user_id": USER, "passage_id": 9, "l1_language_id": 1,
                                   "reproduction": REPRO, "created_at": "2026-11-10T09:00:00+00:00"}}
        self.passages = {9: {"id": 9, "l2_text": GOLD, "l2_language_id": 2, "age_tier": 4,
                             "status": "active", "source_ref_id": SOURCE_TEST, "sentence_start": 0,
                             "sentence_end": 3}}
        self.errors = {9001: error_rows()}
        # the sentence references of the window (test, start, end, l1) -> L1 sentences
        self.l1 = {(SOURCE_TEST, 0, 3, 1): list(L1_SENTENCES)}
        self.sessions, self.items, self.events = {}, {}, []
        self.grading_calls = []
        self.ids = itertools.count(1)
        self.lock_held = set()
        self.fail_insert_session = False
        self.leave_session_without_items = 0
        # the kind CHECK of dt_repair_event: drill_finished needs migrations/dt_repair_drill_event.sql
        self.allowed_kinds = {"step_opened", "hint_shown", "revision_checked", "answer_shown", "disputed",
                              "kept", "skipped", "episode_closed", "drill_finished"}

    def install(self, mp):
        for name in ("get_submission", "get_passage", "get_error_rows",
                     "get_submissions", "get_passages", "get_error_rows_for", "update_items",
                     "get_session", "get_session_by_submission", "update_session",
                     "open_sessions", "get_item", "get_items", "update_item",
                     "due_candidates", "expire_items", "acquire_check_lock", "release_check_lock",
                     "insert_event", "get_check_event", "get_drill_event", "last_episode_event",
                     "check_events", "insert_grading_call"):
            mp.setattr(store, name, getattr(self, name))
        mp.setattr(repair_sentences, "load_l1_texts", self.load_l1_texts)
        mp.setattr(atomic_save, "save_repair_session", self.save_repair_session)

    def insert_grading_call(self, db, row):
        self.grading_calls.append(dict(row))

    # existing tables
    def get_submission(self, db, sid):
        return copy.deepcopy(self.submissions.get(sid))

    def get_passage(self, db, pid):
        return copy.deepcopy(self.passages.get(pid))

    def get_error_rows(self, db, sid):
        return copy.deepcopy(self.errors.get(sid, []))

    def get_submissions(self, db, sids):
        return {i: self.get_submission(db, i) for i in sids if i in self.submissions}

    def get_passages(self, db, pids):
        return {i: self.get_passage(db, i) for i in pids if i in self.passages}

    def get_error_rows_for(self, db, sids):
        return {i: self.get_error_rows(db, i) for i in sids}

    def update_items(self, db, item_ids, fields):
        for iid in item_ids:
            self.update_item(db, iid, fields)

    def load_l1_texts(self, db, windows):
        """Stands in for repair.sentences.load_l1_texts (the sentence references)."""
        return {w: list(self.l1[w]) if self.l1.get(w) else None for w in windows if w}

    # sessions
    def insert_session(self, db, row):
        if self.fail_insert_session:
            raise RuntimeError('relation "public.dt_repair_session" does not exist')
        for s in self.sessions.values():
            if s["submission_id"] == row["submission_id"]:
                return copy.deepcopy(s)
        sid = 500 + next(self.ids)
        self.sessions[sid] = {"id": sid, "created_at": NOW.isoformat(), "closed_early": None,
                              "finished_at": None, "total_ms": None, **copy.deepcopy(row)}
        return copy.deepcopy(self.sessions[sid])

    def save_repair_session(self, db, session_row, item_rows):
        """dt_save_repair_session (ADR-061): the session and its items in one transaction; an
        existing session for the submission is returned as it is and gets items only while it has
        none. ``leave_session_without_items`` models a session as an older version of the code
        could leave it (the session row stored, the items insert failed)."""
        if self.leave_session_without_items:
            self.leave_session_without_items -= 1
            self.insert_session(db, session_row)
            raise RuntimeError("items insert failed")
        session = self.insert_session(db, session_row)
        if item_rows and not self.get_items(db, session["id"]):
            self.insert_items(db, [{**row, "session_id": session["id"]} for row in item_rows])
        return session

    def get_session(self, db, sid):
        return copy.deepcopy(self.sessions.get(sid))

    def get_session_by_submission(self, db, sub):
        return next((copy.deepcopy(s) for s in self.sessions.values() if s["submission_id"] == sub), None)

    def update_session(self, db, sid, fields):
        self.sessions[sid].update(copy.deepcopy(fields))

    def open_sessions(self, db, user_id, limit=20):
        return [copy.deepcopy(s) for s in self.sessions.values()
                if s["user_id"] == user_id and s["status"] == "open"]

    # items
    def insert_items(self, db, rows):
        out = []
        for row in rows:
            iid = 7000 + next(self.ids)
            item = {"id": iid, "sitting": 0, "sitting_open": False, "hint_level": 0, "checks_used": 0,
                    "calls_used": 0, "last_text": None, "opened_at": None, "check_lock_until": None,
                    "outcome": None, "answer_reason": None, "max_hint_level": None, "n_checks": 0,
                    "time_ms": None, "first_edit_ms": None, "closed_at": None, "queue_status": "none",
                    "queued_at": None, "due_on": None, "not_before": None, "expires_at": None,
                    "failed_sittings": 0, "hinted_sittings": 0, "last_practiced_at": None}
            item.update(copy.deepcopy(row))
            self.items[iid] = item
            out.append(copy.deepcopy(item))
        return out

    def get_item(self, db, iid):
        return copy.deepcopy(self.items.get(iid))

    def get_items(self, db, sid):
        return [copy.deepcopy(i) for i in sorted(self.items.values(), key=lambda i: i["id"])
                if i["session_id"] == sid]

    def update_item(self, db, iid, fields):
        json.dumps(fields)  # what goes to PostgREST must serialise
        self.items[iid].update(copy.deepcopy(fields))

    def due_candidates(self, db, user_id, l2):
        return [copy.deepcopy(i) for i in self.items.values()
                if i["user_id"] == user_id and i["l2_language_id"] == l2 and i["queue_status"] == "due"]

    def expire_items(self, db, user_id, l2, now_iso):
        for i in self.items.values():
            if i["queue_status"] == "due" and i["expires_at"] and i["expires_at"] <= now_iso:
                i["queue_status"] = "expired"

    def acquire_check_lock(self, db, iid, now_iso, until_iso):
        if iid in self.lock_held:
            return False
        self.lock_held.add(iid)
        return True

    def release_check_lock(self, db, iid):
        self.lock_held.discard(iid)

    # events
    def insert_event(self, db, row):
        json.dumps(row)
        if row["kind"] not in self.allowed_kinds:
            raise RuntimeError('{"code": "23514", "message": "new row for relation \\"dt_repair_event\\" '
                               'violates check constraint \\"dt_repair_event_kind_check\\""}')
        if row.get("client_check_id") and any(
                e["item_id"] == row["item_id"] and e.get("client_check_id") == row["client_check_id"]
                for e in self.events):
            raise store.DuplicateCheck("23505")
        ev = {"id": len(self.events) + 1, **copy.deepcopy(row)}
        self.events.append(ev)
        return ev

    def get_check_event(self, db, iid, ccid):
        return next((copy.deepcopy(e) for e in self.events
                     if e["item_id"] == iid and e.get("client_check_id") == ccid), None)

    def get_drill_event(self, db, iid, sitting):
        return next((copy.deepcopy(e) for e in self.events
                     if e["item_id"] == iid and e["kind"] == "drill_finished"
                     and e.get("sitting") == sitting), None)

    def check_events(self, db, iid, sitting):
        return [copy.deepcopy(e) for e in self.events
                if e["item_id"] == iid and e["kind"] == "revision_checked" and e.get("sitting") == sitting]

    def last_episode_event(self, db, iid):
        evs = [e for e in self.events if e["item_id"] == iid and e["kind"] == "episode_closed"]
        return copy.deepcopy(evs[-1]) if evs else None

    def kinds(self, iid):
        return [e["kind"] for e in self.events if e["item_id"] == iid]


NOW = datetime(2026, 11, 14, 12, 0, tzinfo=timezone.utc)


class Clock:
    def __init__(self):
        self.now = NOW

    def __call__(self):
        return self.now


class FakeRecheck:
    """Replaces recheck.recheck_sentence; ``script`` is a list of results."""

    def __init__(self):
        self.script, self.calls = [], []

    def ok(self, *errors):
        self.script.append({"status": "ok", "errors": list(errors), "model": "m", "prompt_version": "v2",
                            "prompt_variant": "v2", "tokens": {"in": 2000, "out": 70, "cached": 1800},
                            "cost_usd": 0.00008, "latency_ms": 1300})

    def fail(self, status="timeout"):
        self.script.append({"status": status, "errors": [], "model": "m", "prompt_version": "v2",
                            "prompt_variant": "v2", "tokens": {"in": 0, "out": 0, "cached": None},
                            "cost_usd": None, "latency_ms": 5000})

    def __call__(self, db, **kw):
        self.calls.append(kw)
        return self.script.pop(0)


def rc_err(subtype, severity, span, form, corrected="", conf="high"):
    return {"subtype": subtype, "severity": severity, "confidence": 0.9, "confidence_label": conf,
            "span": span, "learner_form": form, "corrected_form": corrected,
            "correction_source": "model_quote", "span_source": "exact", "model_note": None}


@pytest.fixture
def scenario(monkeypatch):
    store.reset_availability()
    fs = FakeStore()
    fs.install(monkeypatch)
    clock = Clock()
    rc = FakeRecheck()
    credits = []
    monkeypatch.setattr(service, "_now", clock)
    monkeypatch.setattr(service, "_local_today", lambda db, u, l2: clock.now.date())
    monkeypatch.setattr(service, "_local_date_of", lambda db, u, l2, inst: str(inst)[:10])
    monkeypatch.setattr(service, "_lang_code", lambda lid: LANG_CODE.get(lid))
    monkeypatch.setattr(service, "_taxonomy", lambda db: None)
    monkeypatch.setattr(service, "_credit", lambda db, *a: credits.append(a))
    monkeypatch.setattr(budget, "recheck_allowed", lambda db, u: True)
    monkeypatch.setattr(recheck, "recheck_sentence", rc)

    class S:
        pass
    s = S()
    s.store, s.clock, s.rc, s.credits = fs, clock, rc, credits
    yield s
    store.reset_availability()


def submit(scenario, rows=None):
    rows = error_rows() if rows is None else rows
    scenario.store.errors[9001] = rows
    sub = {k: scenario.store.submissions[9001][k] for k in ("id", "user_id", "passage_id", "l1_language_id")}
    return hooks.after_grade(None, user_id=USER, submission_row=sub,
                             passage=scenario.store.passages[9], contract=contract_for(rows),
                             reproduction=REPRO)


def assert_no_secrets(obj, secrets=SECRETS):
    blob = json.dumps(obj, ensure_ascii=False)
    for s in secrets:
        assert s not in blob, s


def body(**kw):
    return {"surface": "repair_pass", **kw}


CID = "1b0c5f3e-0000-4000-8000-00000000000{}"


# ---------------------------------------------------------------------------
# Session creation + redaction
# ---------------------------------------------------------------------------

class TestStart:
    def test_open_session_is_redacted(self, scenario):
        resp = submit(scenario)
        assert resp["redacted"] is True and resp["errors"] == [] and resp["diff"] == []
        assert "grader_trace" not in resp and resp["n_errors"] == 2
        rep = resp["repair"]
        assert rep["status"] == "open" and rep["clean"] is False and rep["n_sentences"] == 4
        assert rep["n_clean"] == 2 and rep["prompt_l1_passage"] == L1_TEXT
        steps = rep["steps"]
        assert [s["sentence_index"] for s in steps] == [0, 2]
        assert steps[0]["ladder"] == "full" and steps[0]["hint_rungs"] == [1, 2, 3]
        assert steps[1]["ladder"] == "short" and steps[1]["hint_rungs"] == [1]
        assert steps[0]["learner_sentence"] == "It's a sick way to learn by doing."
        assert steps[0]["prompt_l1"] == "这是一个在实践中学习的好方法。"
        assert steps[0]["check_cap"] == 4 and steps[0]["where"] is None
        assert_no_secrets(resp)

    def test_clean(self, scenario):
        resp = submit(scenario, rows=[])
        assert resp["repair"]["clean"] is True and resp["repair"]["status"] == "finished"
        assert resp["repair"]["steps"] == [] and "redacted" not in resp

    def test_band_one_opens_the_pass_by_default(self, scenario):
        rows = error_rows()
        c = contract_for(rows)
        c["scores"]["accuracy"] = 1
        scenario.store.errors[9001] = rows
        sub = scenario.store.submissions[9001]
        resp = hooks.after_grade(None, user_id=USER, submission_row=sub, passage=scenario.store.passages[9],
                                 contract=c, reproduction=REPRO)
        assert resp["repair"]["status"] == "open" and resp["repair"]["steps"]

    def test_bypass_by_flagged_count(self, scenario, monkeypatch):
        monkeypatch.setattr(settings, "DT_REPAIR_BYPASS_FLAGGED", 1)
        rows = error_rows()
        c = contract_for(rows)
        scenario.store.errors[9001] = rows
        sub = scenario.store.submissions[9001]
        resp = hooks.after_grade(None, user_id=USER, submission_row=sub, passage=scenario.store.passages[9],
                                 contract=c, reproduction=REPRO)
        assert resp["repair"]["status"] == "bypassed" and resp["repair"]["steps"] == []
        assert resp["errors"] == c["errors"]
        items = list(scenario.store.items.values())
        assert all(i["outcome"] == "shown_directly" and i["queue_status"] == "due" for i in items)
        assert all(i["step_order"] is None for i in items)

    def test_not_eligible_returns_the_same_contract(self, scenario):
        c = contract_for(error_rows())
        c["grader_trace"] = {"tier": "tier2"}
        sub = scenario.store.submissions[9001]
        assert hooks.after_grade(None, user_id=USER, submission_row=sub,
                                 passage=scenario.store.passages[9], contract=c) is c

    def test_missing_tables_return_the_full_contract(self, scenario):
        scenario.store.fail_insert_session = True
        c = contract_for(error_rows())
        sub = scenario.store.submissions[9001]
        assert hooks.after_grade(None, user_id=USER, submission_row=sub,
                                 passage=scenario.store.passages[9], contract=c, reproduction=REPRO) is c


class TestCachedSessionWithoutItems:
    """B-05: before ADR-061 the session row and its items were two inserts, and a failed items
    insert left an open session with no items (the cached re-submit path used to serve it as a
    redacted grade with zero steps for 24 h). New sessions are written in one transaction, but
    sessions already stored this way are still healed on the cached path."""

    @staticmethod
    def _fail_items_once(scenario, monkeypatch, times=1):
        scenario.store.leave_session_without_items = times

    def test_items_are_recreated_on_the_cached_path(self, scenario, monkeypatch):
        self._fail_items_once(scenario, monkeypatch)
        first = submit(scenario)
        assert "repair" not in first and "redacted" not in first  # full grade, as today
        [session] = scenario.store.sessions.values()
        assert session["status"] == "open" and scenario.store.items == {}

        c = contract_for(error_rows())
        resp = hooks.for_cached(None, USER, 9001, c)
        assert resp["redacted"] is True
        assert resp["repair"]["session_id"] == session["id"]
        assert [s["sentence_index"] for s in resp["repair"]["steps"]] == [0, 2]
        assert len(scenario.store.sessions) == 1 and len(scenario.store.items) == 2
        assert_no_secrets(resp)

    def test_full_grade_when_the_items_cannot_be_recreated(self, scenario, monkeypatch):
        self._fail_items_once(scenario, monkeypatch, times=2)
        submit(scenario)
        c = contract_for(error_rows())
        resp = hooks.for_cached(None, USER, 9001, c)
        assert resp == c and "redacted" not in resp
        assert scenario.store.items == {}

    def test_full_grade_when_the_replan_finds_nothing_to_insert(self, scenario, monkeypatch):
        self._fail_items_once(scenario, monkeypatch)
        submit(scenario)
        scenario.store.errors[9001] = []  # the error rows are gone: nothing to plan
        c = contract_for(error_rows())
        resp = hooks.for_cached(None, USER, 9001, c)
        assert "redacted" not in resp and resp["errors"] == c["errors"]
        assert scenario.store.items == {}

    def test_a_clean_session_without_items_is_left_alone(self, scenario, monkeypatch):
        submit(scenario, rows=[])
        [session] = scenario.store.sessions.values()
        assert session["status"] == "finished" and scenario.store.items == {}
        before = copy.deepcopy(scenario.store.sessions)

        def no_insert(db, session_row, rows):
            raise AssertionError("a finished session must not be re-planned")
        monkeypatch.setattr(atomic_save, "save_repair_session", no_insert)
        resp = hooks.for_cached(None, USER, 9001, contract_for([]))
        assert resp["repair"]["clean"] is True and "redacted" not in resp
        assert scenario.store.sessions == before

    def test_an_open_session_with_items_makes_no_extra_writes(self, scenario, monkeypatch):
        submit(scenario)
        n_items = len(scenario.store.items)

        def no_insert(db, session_row, rows):
            raise AssertionError("no re-plan for a healthy session")
        monkeypatch.setattr(atomic_save, "save_repair_session", no_insert)
        resp = hooks.for_cached(None, USER, 9001, contract_for(error_rows()))
        assert resp["redacted"] is True and len(resp["repair"]["steps"]) == 2
        assert len(scenario.store.items) == n_items


# ---------------------------------------------------------------------------
# Steps
# ---------------------------------------------------------------------------

def _items(scenario):
    return sorted(scenario.store.items.values(), key=lambda i: i["sentence_index"])


class TestHintsAndChecks:
    def test_full_flow_still_then_fixed(self, scenario):
        submit(scenario)
        first = _items(scenario)[0]
        iid = first["id"]
        opened = service.open_item(None, USER, iid, body())
        assert opened["step"]["hint_level"] == 0
        h1 = service.next_hint(None, USER, iid, body(expected_level=1))
        assert h1["hint"] == {"type": "where", "text": None, "lang": None}
        assert h1["where"] == {"start": 7, "end": 11, "text": "sick", "point": False}
        assert (h1["hint_number"], h1["hint_total"], h1["next"]) == (1, 3, "hint")
        again = service.next_hint(None, USER, iid, body(expected_level=1))
        assert again["hint_level"] == 1
        h2 = service.next_hint(None, USER, iid, body(expected_level=2))
        assert h2["hint"] == {"type": "kind", "text": "语体不符", "lang": "zh"}
        h3 = service.next_hint(None, USER, iid, body(expected_level=3))
        assert h3["hint"]["type"] == "clue" and "“sick”" in h3["hint"]["text"] and h3["next"] == "answer"
        with pytest.raises(service.RepairError) as e:
            service.next_hint(None, USER, iid, body(expected_level=4))
        assert e.value.code == "NO_MORE_HINTS"

        scenario.rc.ok(rc_err("register", "major", [7, 11], "cool", "great"))
        still = service.check(None, USER, iid, body(text="It's a cool way to learn by doing.",
                                                     client_check_id=CID.format(1), first_edit_ms=900))
        assert still["result"] == "still_flagged" and still["reason"] == "target_present"
        assert still["where"] == {"start": 7, "end": 11, "text": "cool", "point": False}
        assert still["checks_used"] == 1 and still["hints_used"] == 3 and still["closed"] is False

        scenario.rc.ok()
        fixed = service.check(None, USER, iid, body(text="It's a great way to learn by doing!",
                                                    client_check_id=CID.format(2)))
        assert fixed["result"] == "fixed" and fixed["closed"] and fixed["outcome"] == "self_repaired"
        assert fixed["answer"] is None
        item = scenario.store.items[iid]
        assert item["max_hint_level"] == 3 and item["queue_status"] == "due" and item["first_edit_ms"] == 900
        kinds = scenario.store.kinds(iid)
        assert kinds == ["step_opened", "hint_shown", "hint_shown", "hint_shown", "revision_checked",
                         "revision_checked", "episode_closed"]
        hint_events = [e for e in scenario.store.events if e["kind"] == "hint_shown"]
        assert [e["hint_source"] for e in hint_events] == ["grader_span", "template", "template"]
        assert hint_events[1]["hint_template_id"] == "register.zh.kind"
        checks = [e for e in scenario.store.events if e["kind"] == "revision_checked"]
        assert checks[0]["text"] == "It's a cool way to learn by doing." and checks[0]["latency_ms"] == 1300
        assert checks[0]["tokens_in"] == 2000 and checks[0]["cost_usd"] == 0.00008
        assert checks[0]["result_detail"]["r"] == "target_present"
        assert len(scenario.rc.calls) == 2
        assert scenario.rc.calls[0]["reference_sentence"] == "It's a great way to learn by doing."

    def test_no_secrets_before_reveal(self, scenario):
        responses = [submit(scenario)]
        first, second = _items(scenario)
        responses.append(service.get_session(None, USER, 9001))
        for iid in (first["id"], second["id"]):
            responses.append(service.open_item(None, USER, iid, body()))
            responses.append(service.next_hint(None, USER, iid, body(expected_level=1)))
        for lvl in (2, 3):
            responses.append(service.next_hint(None, USER, first["id"], body(expected_level=lvl)))
        scenario.rc.ok(rc_err("register", "major", [7, 11], "cool", "great"))
        responses.append(service.check(None, USER, first["id"], body(
            text="It's a cool way to learn by doing.", client_check_id=CID.format(1))))
        responses.append(service.check(None, USER, first["id"], body(
            text="It's a cool way to learn by doing.", client_check_id=CID.format(2))))  # unchanged
        for r in responses:
            assert_no_secrets(r)
        # After the reveal of sentence 0 its answer is there, sentence 2's is not.
        rev = service.reveal(None, USER, first["id"], body(reason="asked"))
        assert rev["answer"]["answer_sentence"] == "It's a great way to learn by doing."
        assert_no_secrets(service.get_session(None, USER, 9001),
                          ["You can make many things with it.", EXPLANATION_2])

    def test_unchanged_makes_no_call_and_no_event(self, scenario):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        r = service.check(None, USER, iid, body(text="  It's a sick way to\nlearn by doing. ",
                                                client_check_id=CID.format(1)))
        assert r["result"] == "unchanged" and scenario.rc.calls == []
        assert "revision_checked" not in scenario.store.kinds(iid)

    def test_tier0_equal_makes_no_call(self, scenario):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        r = service.check(None, USER, iid, body(text="It's a great way to learn by doing.",
                                                client_check_id=CID.format(1)))
        assert r["result"] == "fixed" and scenario.rc.calls == []
        assert scenario.store.items[iid]["queue_status"] == "none"  # fixed with no hint: not queued

    def test_replay_returns_stored_result_without_a_call(self, scenario):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        scenario.rc.ok(rc_err("register", "major", [7, 11], "cool", "great"))
        b = body(text="It's a cool way to learn by doing.", client_check_id=CID.format(1))
        first = service.check(None, USER, iid, b)
        again = service.check(None, USER, iid, b)
        assert again == first and len(scenario.rc.calls) == 1

    def test_check_in_progress(self, scenario):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        scenario.store.lock_held.add(iid)
        with pytest.raises(service.RepairError) as e:
            service.check(None, USER, iid, body(text="It's a cool way.", client_check_id=CID.format(1)))
        assert e.value.code == "CHECK_IN_PROGRESS"

    def test_alternative_is_no_issue_found_with_answer(self, scenario):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        scenario.rc.ok()
        r = service.check(None, USER, iid, body(text="It's a fine way to learn by doing.",
                                                client_check_id=CID.format(1)))
        assert r["result"] == "no_issue_found" and r["outcome"] == "repaired_alternative"
        assert r["answer"]["heading"] == "no_issue"

    def test_auto_reveal_at_cap(self, scenario):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        for n in range(4):
            scenario.rc.ok(rc_err("register", "major", [7, 11], f"c{n}l", "great"))
            r = service.check(None, USER, iid, body(text=f"It's a c{n}l way to learn by doing.",
                                                    client_check_id=CID.format(n)))
        assert r["closed"] and r["auto_reveal"] and r["outcome"] == "answer_shown"
        assert r["checks_used"] == 4 and r["answer"]["heading"] == "compare"
        item = scenario.store.items[iid]
        assert item["answer_reason"] == "auto_cap" and item["hint_level"] == 4
        assert item["queue_status"] == "due"

    def test_error_keeps_item_open(self, scenario):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        scenario.rc.fail("timeout")
        r = service.check(None, USER, iid, body(text="It's a cool way to learn by doing.",
                                                client_check_id=CID.format(1)))
        assert r["result"] == "error" and r["reason"] == "timeout" and not r["closed"]
        assert r["checks_used"] == 0
        ev = [e for e in scenario.store.events if e["kind"] == "revision_checked"][0]
        assert ev["result"] == "error" and ev["text"] == "It's a cool way to learn by doing."
        scenario.rc.fail("malformed")
        r = service.check(None, USER, iid, body(text="It's a cool way to learn by doing.",
                                                client_check_id=CID.format(2)))
        assert r["result"] == "error" and r["reason"] == "call_failed"

    def test_a_failed_check_stores_its_reason(self, scenario):
        submit(scenario)
        item = _items(scenario)[0]
        scenario.rc.fail("call_failed")
        scenario.rc.script[-1].update(error="AuthenticationError: 401 API key expired.",
                                      call_status="call_failed")
        r = service.check(None, USER, item["id"], body(text="It's a cool way to learn by doing.",
                                                       client_check_id=CID.format(1)))
        (row,) = scenario.store.grading_calls
        assert row["submission_id"] == 9001 and row["flow"] == "repair_recheck"
        assert row["status"] == "call_failed" and row["role"] == "primary"
        assert row["error"] == "AuthenticationError: 401 API key expired."
        assert "401" not in json.dumps(r)

    def test_a_successful_check_stores_no_grading_call(self, scenario):
        submit(scenario)
        scenario.rc.ok()
        service.check(None, USER, _items(scenario)[0]["id"],
                      body(text="It's a cool way to learn by doing.", client_check_id=CID.format(1)))
        assert scenario.store.grading_calls == []

    def test_a_reason_that_cannot_be_stored_never_fails_the_check(self, scenario, monkeypatch):
        submit(scenario)
        iid = _items(scenario)[0]["id"]

        def boom(db, row):
            raise RuntimeError("insert failed")

        monkeypatch.setattr(store, "insert_grading_call", boom)
        scenario.rc.fail("call_failed")
        r = service.check(None, USER, iid, body(text="It's a cool way to learn by doing.",
                                                client_check_id=CID.format(1)))
        assert r["result"] == "error" and r["reason"] == "call_failed"
        assert [e["result"] for e in scenario.store.events if e["kind"] == "revision_checked"] == ["error"]

    def test_budget_exhausted(self, scenario, monkeypatch):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        monkeypatch.setattr(budget, "recheck_allowed", lambda db, u: False)
        r = service.check(None, USER, iid, body(text="It's a cool way.", client_check_id=CID.format(1)))
        assert r["result"] == "budget_exhausted" and r["closed"] and r["answer"]
        assert scenario.store.items[iid]["answer_reason"] == "budget" and scenario.rc.calls == []

    def test_calls_per_sitting_cap(self, scenario, monkeypatch):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        scenario.store.items[iid]["calls_used"] = settings.DT_REPAIR_MAX_CALLS_PER_SITTING
        r = service.check(None, USER, iid, body(text="It's a cool way.", client_check_id=CID.format(1)))
        assert r["result"] == "budget_exhausted"

    def test_new_error_switches_active_for_hints(self, scenario):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        service.next_hint(None, USER, iid, body(expected_level=1))
        scenario.rc.ok(rc_err("preposition", "major", [17, 20], "for", "to"))
        r = service.check(None, USER, iid, body(text="It's a great way for learn by doing.",
                                                client_check_id=CID.format(1)))
        assert r["reason"] == "new_error" and r["where"]["text"] == "for"
        h2 = service.next_hint(None, USER, iid, body(expected_level=2))
        assert h2["hint"]["text"] == "介词"

    @pytest.mark.parametrize("text,code", [("", "BAD_REQUEST"), ("x" * 401, "TEXT_TOO_LONG"),
                                           ("y" * 120, "TEXT_TOO_LONG"), (5, "BAD_REQUEST")])
    def test_text_validation(self, scenario, text, code):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        with pytest.raises(service.RepairError) as e:
            service.check(None, USER, iid, body(text=text, client_check_id=CID.format(1)))
        assert e.value.code == code and e.value.status == 400

    def test_missing_client_check_id(self, scenario):
        submit(scenario)
        with pytest.raises(service.RepairError) as e:
            service.check(None, USER, _items(scenario)[0]["id"], body(text="x"))
        assert e.value.code == "BAD_REQUEST"


class TestLastTryAndAttempts:
    """The issue in the text just checked (from the second failed check), the answer screen
    built on the last try, and the attempts review sent when the step closes."""

    def _still(self, scenario, iid, n, word):
        scenario.rc.ok(rc_err("register", "major", [7, 7 + len(word)], word, "great"))
        return service.check(None, USER, iid, body(text=f"It's a {word} way to learn by doing.",
                                                   client_check_id=CID.format(n)))

    def test_issue_is_shown_from_the_second_failed_check_without_a_hint(self, scenario):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        first = self._still(scenario, iid, 1, "cool")
        assert first["where"] is None and first["kind"] is None
        second = self._still(scenario, iid, 2, "neat")
        assert second["where"] == {"start": 7, "end": 11, "text": "neat", "point": False}
        assert second["kind"] == {"text": "语体不符", "lang": "zh"}
        assert scenario.store.items[iid]["hint_level"] == 0       # not counted as a hint
        assert second["hints_used"] == 0 and second["attempts"] is None

    def test_reveal_shows_the_last_try_and_its_correction(self, scenario):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        self._still(scenario, iid, 1, "cool")
        r = service.reveal(None, USER, iid, body(reason="asked"))
        a = r["answer"]
        assert a["learner_sentence"] == "It's a sick way to learn by doing."     # unchanged
        assert a["last_sentence"] == "It's a cool way to learn by doing."
        assert a["last_marks"] == [[7, 11]]
        assert a["corrected_sentence"] == "It's a great way to learn by doing."
        assert a["corrected_marks"] == [[7, 12]]
        assert r["drill"]["copy_text"] == a["answer_sentence"]                   # the drill is unchanged
        again = service.reveal(None, USER, iid, body(reason="asked"))            # closed: same answer
        assert again["answer"] == a and again["attempts"] == r["attempts"]

    def test_reveal_without_a_check_has_no_last_try(self, scenario):
        submit(scenario)
        r = service.reveal(None, USER, _items(scenario)[1]["id"], body(reason="asked"))
        a = r["answer"]
        assert a["last_sentence"] is None and a["corrected_sentence"] is None
        assert r["attempts"] is None

    def test_fixed_sends_every_attempt_and_what_kept_coming_up(self, scenario):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        self._still(scenario, iid, 1, "cool")
        scenario.rc.fail("timeout")                                               # errors are not attempts
        service.check(None, USER, iid, body(text="It's a rad way to learn by doing.",
                                            client_check_id=CID.format(2)))
        self._still(scenario, iid, 3, "neat")
        scenario.rc.ok()
        r = service.check(None, USER, iid, body(text="It's a great way to learn by doing!",
                                                client_check_id=CID.format(4)))
        assert r["result"] == "fixed"
        att = r["attempts"]["attempts"]
        assert [x["result"] for x in att] == ["original", "still_flagged", "still_flagged", "fixed"]
        assert att[0]["text"] == "It's a sick way to learn by doing." and att[0]["marks"] == [[7, 11]]
        assert att[2]["text"] == "It's a neat way to learn by doing." and att[2]["marks"] == [[7, 11]]
        assert att[3]["marks"] == [] and att[3]["kinds"] == []
        assert att[1]["kinds"] == [{"slug": "register", "text": "语体不符", "lang": "zh"}]
        assert r["attempts"]["common"] == [{"slug": "register", "text": "语体不符", "lang": "zh", "count": 3}]
        # the replay of the same check returns the same review
        replay = service.check(None, USER, iid, body(text="It's a great way to learn by doing!",
                                                     client_check_id=CID.format(4)))
        assert replay["attempts"] == r["attempts"]
        # a fixed step's answer never shows its (accepted) last try as a mistake
        shown = service.reveal(None, USER, iid, body(reason="asked"))
        assert shown["answer"]["last_sentence"] is None

    def test_whole_sentence_correction_has_no_corrected_try(self, scenario):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        err = rc_err("register", "major", [7, 11], "cool", "great")
        err["correction_source"] = "reference_sentence"
        scenario.rc.ok(err)
        service.check(None, USER, iid, body(text="It's a cool way to learn by doing.",
                                            client_check_id=CID.format(1)))
        a = service.reveal(None, USER, iid, body(reason="asked"))["answer"]
        assert a["last_sentence"] == "It's a cool way to learn by doing." and a["last_marks"] == [[7, 11]]
        assert a["corrected_sentence"] is None


class TestRevealDisputeFinish:
    def test_reveal_answer_object(self, scenario):
        submit(scenario)
        second = _items(scenario)[1]
        r = service.reveal(None, USER, second["id"], body(reason="asked"))
        a = r["answer"]
        assert r["outcome"] == "answer_shown" and a["heading"] == "compare"
        assert a["learner_sentence"] == "You can make many things without it."
        assert a["answer_sentence"] == "You can make many things with it."
        ls = a["learner_marks"][0]
        assert a["learner_sentence"][ls[0]:ls[1]] == "without"
        am = a["answer_marks"][0]
        assert a["answer_sentence"][am[0]:am[1]] == "with"
        assert a["explanation"] == EXPLANATION_2 and a["explanation_lang"] == "zh" and a["l2"] == "en"
        again = service.reveal(None, USER, second["id"], body(reason="asked"))
        assert again["answer"] == a
        assert scenario.store.kinds(second["id"]).count("answer_shown") == 1

    def test_model_note_explanation(self, scenario):
        submit(scenario)
        r = service.reveal(None, USER, _items(scenario)[0]["id"], body(reason="asked"))
        assert r["answer"]["explanation"] == NOTE

    def test_reference_sentence_correction_is_unmarked(self, scenario):
        rows = error_rows()
        rows[1]["correction_source"] = "reference_sentence"
        submit(scenario, rows)
        a = service.reveal(None, USER, _items(scenario)[1]["id"], body(reason="asked"))["answer"]
        assert a["learner_marks"] == [] and a["answer_marks"] == []

    def test_dispute(self, scenario):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        r = service.dispute(None, USER, iid, body())
        assert r["outcome"] == "disputed" and r["answer"]["heading"] == "disputed"
        assert scenario.store.items[iid]["queue_status"] == "none"
        assert service.dispute(None, USER, iid, body())["outcome"] == "disputed"

    def test_unsure_dispute_is_kept(self, scenario):
        rows = error_rows()
        rows[0]["confidence"] = 0.3
        submit(scenario, rows)
        iid = _items(scenario)[0]["id"]
        assert scenario.store.items[iid]["step_kind"] == "unsure"
        r = service.dispute(None, USER, iid, body())
        assert r == {"item_id": iid, "closed": True, "outcome": "unsure_dismissed", "answer": None,
                     "back_later": None, "attempts": None}
        assert "kept" in scenario.store.kinds(iid)

    def test_finish_and_summary_and_result(self, scenario, monkeypatch):
        submit(scenario)
        first, second = _items(scenario)
        service.check(None, USER, first["id"], body(text="It's a great way to learn by doing.",
                                                    client_check_id=CID.format(1)))
        with pytest.raises(service.RepairError) as e:
            service.full_result(None, USER, 9001)
        assert e.value.code == "REPAIR_IN_PROGRESS"
        r = service.finish(None, USER, 501, {"closed_early": True, "active_ms": 400000})
        assert r["session_status"] == "finished" and r["result_available"]
        assert r["summary"] == {"fixed_yourself": 1, "needed_help": 0, "saved_to_practice": 1}
        assert scenario.store.items[second["id"]]["outcome"] == "skipped"
        assert scenario.credits == [(USER, 2, 300, "dt_repair_session", 501)]
        assert service.finish(None, USER, 501, {"closed_early": False}) == r
        import routes.dual_translation as dt_routes
        monkeypatch.setattr(dt_routes, "_cached_grade", lambda db, sid: {"errors": ["full"]})
        assert service.full_result(None, USER, 9001) == {"errors": ["full"]}
        with pytest.raises(service.RepairError) as e:
            service.check(None, USER, second["id"], body(text="x y", client_check_id=CID.format(9)))
        assert e.value.code == "ITEM_CLOSED"

    def test_stale_session_is_abandoned_on_read(self, scenario):
        submit(scenario)
        scenario.clock.now = NOW + timedelta(hours=25)
        s = service.get_session(None, USER, 9001)
        assert s["status"] == "abandoned" and all(st["state"] == "closed" for st in s["steps"])

    def test_session_closed_409(self, scenario):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        scenario.store.sessions[501]["status"] = "finished"
        with pytest.raises(service.RepairError) as e:
            service.open_item(None, USER, iid, body())
        assert e.value.code == "SESSION_CLOSED"


class TestOwnership:
    def test_not_owner(self, scenario):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        for fn, args in ((service.open_item, (iid, body())), (service.check, (iid, body())),
                         (service.next_hint, (iid, body(expected_level=1))),
                         (service.reveal, (iid, body(reason="asked"))), (service.dispute, (iid, body())),
                         (service.finish, (501, {"closed_early": False})),
                         (service.get_session, (9001,)), (service.full_result, (9001,))):
            with pytest.raises(service.RepairError) as e:
                fn(None, OTHER, *args)
            assert e.value.status == 403

    def test_not_found(self, scenario):
        with pytest.raises(service.RepairError) as e:
            service.open_item(None, USER, 1, body())
        assert e.value.status == 404
        with pytest.raises(service.RepairError) as e:
            service.get_session(None, USER, 9001)
        assert e.value.code == "NO_SESSION"


class TestDailyPractice:
    def _queue_one(self, scenario):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        service.reveal(None, USER, iid, body(reason="asked"))
        service.finish(None, USER, 501, {"closed_early": False})
        return iid

    def test_due_selection_and_sitting(self, scenario):
        iid = self._queue_one(scenario)
        assert service.practice_due(None, USER, 2)["items"] == []  # not before tomorrow + 20 h
        scenario.clock.now = NOW + timedelta(days=1, hours=1)
        due = service.practice_due(None, USER, 2)
        assert due["total_due"] == 2  # sentence 0 (answer shown) and 2 (skipped at finish)
        step = next(s for s in due["items"] if s["item_id"] == iid)
        assert step["hint_level"] == 1 and step["check_cap"] == 3 and step["from_date"] == "2026-11-10"
        assert step["where"]["text"] == "sick" and step["state"] == "open"
        assert_no_secrets(due)
        daily = {"surface": "daily_practice"}
        opened = service.open_item(None, USER, iid, daily)["step"]
        assert opened["hint_level"] == 1 and scenario.store.items[iid]["sitting"] == 1
        scenario.rc.ok()
        r = service.check(None, USER, iid, {**daily, "text": "It's a great way to learn by doing!",
                                            "client_check_id": CID.format(5),
                                            "active_ms": 50000, "client_event_id": CID.format(7)})
        assert r["result"] == "fixed" and r["hints_used"] == 0
        assert scenario.store.items[iid]["queue_status"] == "resolved"
        assert scenario.credits[-1] == (USER, 2, 50, "dt_repair_event", CID.format(7))

    def test_not_due_and_skip(self, scenario):
        iid = self._queue_one(scenario)
        daily = {"surface": "daily_practice"}
        with pytest.raises(service.RepairError) as e:
            service.open_item(None, USER, iid, daily)
        assert e.value.code == "NOT_DUE"
        scenario.clock.now = NOW + timedelta(days=1, hours=1)
        service.open_item(None, USER, iid, daily)
        service.skip(None, USER, iid, daily)
        item = scenario.store.items[iid]
        # 2026-11-30: a sentence skipped in daily practice is not served again
        assert item["queue_status"] == "retired" and item.get("due_on") in (None, "2026-11-15")
        assert item["failed_sittings"] == 0
        assert iid not in [s["item_id"] for s in service.practice_due(None, USER, 2)["items"]]
        with pytest.raises(service.RepairError) as e:
            service.skip(None, USER, iid, body())
        assert e.value.status == 400

    def test_the_daily_batch_is_six(self):
        assert settings.DT_REPAIR_DAILY_ITEMS == 6

    def test_closing_the_sheet_on_a_sentence_keeps_it_queued(self, scenario):
        """closed_early: the learner closed the practice sheet, not "Skip this
        sentence": the item stays, back tomorrow, not counted as failed."""
        iid = self._queue_one(scenario)
        daily = {"surface": "daily_practice"}
        scenario.clock.now = NOW + timedelta(days=1, hours=1)
        service.open_item(None, USER, iid, daily)
        service.skip(None, USER, iid, {**daily, "closed_early": True})
        item = scenario.store.items[iid]
        assert item["queue_status"] == "due" and item["due_on"] == "2026-11-16"
        assert item["failed_sittings"] == 0

    def test_summary_counts_due_and_more_and_writes_nothing(self, scenario):
        self._queue_one(scenario)
        before = copy.deepcopy(scenario.store.items)
        assert service.practice_summary(None, USER, 2) == {"due": 0, "more": 2}
        assert scenario.store.items == before
        scenario.clock.now = NOW + timedelta(days=1, hours=1)
        assert service.practice_summary(None, USER, 2) == {"due": 2, "more": 0}

    def test_ahead_continues_past_what_is_due_and_pulls_items_forward(self, scenario):
        iid = self._queue_one(scenario)
        assert service.practice_due(None, USER, 2)["items"] == []          # nothing due yet
        due = service.practice_due(None, USER, 2, ahead=True)
        assert due["total_due"] == 2 and iid in [s["item_id"] for s in due["items"]]
        item = scenario.store.items[iid]
        assert item["due_on"] == "2026-11-14" and item["not_before"].startswith("2026-11-14T12:00:00")
        # pulled forward, so it opens like any due item (no NOT_DUE)
        step = service.open_item(None, USER, iid, {"surface": "daily_practice"})["step"]
        assert step["item_id"] == iid

    def test_ahead_puts_due_items_first_and_leaves_later_ones_alone(self, scenario):
        iid = self._queue_one(scenario)
        scenario.clock.now = NOW + timedelta(days=1, hours=1)
        later = scenario.store.items[iid]
        later_id = next(i for i in scenario.store.items if i != iid)
        scenario.store.items[later_id].update(due_on="2026-12-25", not_before="2026-12-25T00:00:00+00:00")
        out = service.practice_due(None, USER, 2, ahead=True)
        assert [s["item_id"] for s in out["items"]] == [iid, later_id]
        assert later["queue_status"] == "due"

    def test_ahead_never_serves_what_was_practised_in_the_last_twelve_hours(self, scenario):
        iid = self._queue_one(scenario)
        other = next(i for i in scenario.store.items if i != iid)
        scenario.store.items[iid]["last_practiced_at"] = (NOW - timedelta(hours=1)).isoformat()
        scenario.store.items[other]["last_practiced_at"] = (NOW - timedelta(hours=13)).isoformat()
        assert service.practice_summary(None, USER, 2) == {"due": 0, "more": 1}
        out = service.practice_due(None, USER, 2, ahead=True)
        assert [s["item_id"] for s in out["items"]] == [other]

    def test_ahead_skips_expired_items(self, scenario):
        self._queue_one(scenario)
        for i in scenario.store.items.values():
            i["expires_at"] = (NOW - timedelta(hours=1)).isoformat()
        assert service.practice_due(None, USER, 2, ahead=True)["items"] == []

    def test_daily_reveal_counts_failure(self, scenario):
        iid = self._queue_one(scenario)
        scenario.clock.now = NOW + timedelta(days=1, hours=1)
        daily = {"surface": "daily_practice"}
        service.open_item(None, USER, iid, daily)
        r = service.reveal(None, USER, iid, {**daily, "reason": "asked"})
        assert r["answer"]["heading"] == "compare"
        item = scenario.store.items[iid]
        assert item["failed_sittings"] == 1 and item["due_on"] == "2026-11-17"

    def test_expired_items(self, scenario):
        iid = self._queue_one(scenario)
        scenario.clock.now = NOW + timedelta(days=31)
        assert service.practice_due(None, USER, 2)["total_due"] == 0
        assert scenario.store.items[iid]["queue_status"] == "expired"

    def test_not_served_while_its_session_is_open(self, scenario):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        scenario.store.items[iid].update(queue_status="due", due_on="2026-11-01",
                                         not_before="2026-11-01T00:00:00+00:00",
                                         expires_at="2026-12-30T00:00:00+00:00")
        assert service.count_due(None, USER, 2) == 0


class TestDailyRetranslate:
    """2026-12-01: daily practice / "Review past mistakes" shows the learner their
    mistake, then the sentence in their own language with an empty box (`flow`
    "retranslate", `learner_marks`), instead of the pre-filled "fix your sentence" box."""

    DAILY = {"surface": "daily_practice"}

    def _due(self, scenario, rows=None):
        submit(scenario, rows)
        for iid in [i["id"] for i in _items(scenario)]:
            service.reveal(None, USER, iid, body(reason="asked"))
        service.finish(None, USER, 501, {"closed_early": False})
        scenario.clock.now = NOW + timedelta(days=1, hours=1)
        return {s["sentence_index"]: s for s in service.practice_due(None, USER, 2)["items"]}

    def test_daily_steps_are_retranslations_with_the_mistake_marked(self, scenario):
        steps = self._due(scenario)
        assert set(steps) == {0, 2}
        first, third = steps[0], steps[2]
        assert first["flow"] == third["flow"] == "retranslate"
        assert first["prompt_l1"] == L1_SENTENCES[0]
        assert first["learner_sentence"] == "It's a sick way to learn by doing."
        assert first["learner_marks"] == [[7, 11]]            # "sick"
        start = REPRO.index("You can make")
        assert third["learner_marks"] == [[len("You can make many things "),
                                           len("You can make many things without")]]
        assert REPRO[start + third["learner_marks"][0][0]:start + third["learner_marks"][0][1]] == "without"
        # only where the mistake is, never what it should be
        assert_no_secrets([first, third])

    def test_the_mistake_screen_says_why(self, scenario):
        """The stored explanation of sentence 0 names the answer (“great”), and so does the
        template text: the learner gets the clue for that kind of mistake instead."""
        steps = self._due(scenario)
        (reason,) = steps[0]["reasons"]
        assert reason["kind"] and "sick" in reason["text"] and reason["lang"] == "zh"
        opened = service.open_item(None, USER, steps[0]["item_id"], self.DAILY)["step"]
        assert opened["reasons"] == [reason]

    def test_an_explanation_that_does_not_name_the_answer_is_shown(self, scenario):
        rows = error_rows()
        rows[0]["model_note"] = "“sick” 在这里太口语化了。"
        assert self._due(scenario, rows)[0]["reasons"][0]["text"] == rows[0]["model_note"]

    def test_marks_that_would_cover_the_whole_sentence_are_left_out(self, scenario):
        rows = error_rows()
        sentence = REPRO[:REPRO.index(" Arduino")]
        rows[0].update(span_reproduction=_span(REPRO, sentence), learner_form=sentence,
                       corrected_form="Nothing alike")
        step = self._due(scenario, rows)[0]
        assert step["learner_marks"] == [] and step["reasons"][0]["text"]

    def test_a_passage_rewritten_after_grading_is_served_as_it_reads_now(self, scenario):
        """The offsets and the correction stored with the item belong to the old text."""
        self._due(scenario)
        new = "Doing things is a really great way to learn."
        gold = GOLD.replace("It's a great way to learn by doing.", new).replace("with it", "using it")
        scenario.store.passages[9]["l2_text"] = gold
        third = next(i["id"] for i in _items(scenario) if i["sentence_index"] == 2)
        service.open_item(None, USER, third, self.DAILY)
        answer = service.reveal(None, USER, third, {**self.DAILY, "reason": "asked"})["answer"]
        assert answer["answer_sentence"] == "You can make many things using it."
        assert answer["answer_marks"] == [] and "with it" not in answer["explanation"]

    def test_opening_an_item_gives_the_same_marks(self, scenario):
        steps = self._due(scenario)
        step = service.open_item(None, USER, steps[0]["item_id"], self.DAILY)["step"]
        assert step["flow"] == "retranslate" and step["learner_marks"] == [[7, 11]]
        assert_no_secrets(step)

    def test_an_omission_is_a_zero_width_mark_and_a_whole_sentence_error_has_none(self, scenario):
        rows = error_rows()
        rows[0].update(span_reproduction=[11, 11], learner_form="", corrected_form="very")   # a point
        rows[1].update(span_source="sentence", span_reproduction=_span(REPRO, REPRO[REPRO.index("You can"):
                                                                                 REPRO.index(" This arm")]))
        steps = self._due(scenario, rows)
        assert steps[0]["learner_marks"] == [[11, 11]]
        assert steps[2]["learner_marks"] == []

    def test_every_error_of_the_sentence_is_marked_not_only_the_item_target(self, scenario):
        rows = error_rows()
        rows.append({**rows[0], "id": 103, "severity": "minor", "subtype": "word_choice",
                     "span_reproduction": _span(REPRO, "learn"), "learner_form": "learn",
                     "span_reference": _span(GOLD, "learn")})
        steps = self._due(scenario, rows)
        assert steps[0]["learner_marks"] == [[7, 11], [19, 24]]

    def test_without_a_sentence_level_prompt_the_old_edit_screen_is_used(self, scenario):
        scenario.store.l1 = {}
        steps = self._due(scenario)
        for step in steps.values():
            assert step["flow"] == "edit" and step["learner_marks"] is None and step["prompt_l1"] is None
        opened = service.open_item(None, USER, steps[0]["item_id"], self.DAILY)["step"]
        assert opened["flow"] == "edit" and opened["learner_marks"] is None

    def test_the_repair_pass_is_unchanged(self, scenario):
        submit(scenario)
        for step in service.get_session(None, USER, 9001)["steps"]:
            assert step["flow"] == "edit" and step["learner_marks"] is None

    def test_typing_the_reference_from_an_empty_box_is_fixed_without_a_model_call(self, scenario):
        steps = self._due(scenario)
        iid = steps[0]["item_id"]
        service.open_item(None, USER, iid, self.DAILY)
        r = service.check(None, USER, iid, {**self.DAILY, "text": "It's a great way to learn by doing.",
                                            "client_check_id": CID.format(1)})
        assert r["result"] == "fixed" and r["closed"] and scenario.rc.calls == []
        assert scenario.store.items[iid]["queue_status"] == "resolved"

    def test_a_fresh_translation_is_graded_on_its_own_text(self, scenario):
        """Not an edit of the old sentence: the box starts empty, so the model sees the new
        text, and a new serious error is reported where it sits in that text."""
        steps = self._due(scenario)
        iid = steps[0]["item_id"]
        service.open_item(None, USER, iid, self.DAILY)
        text = "It is a good method of learning by doing."
        at = text.index("method")
        scenario.rc.ok(rc_err("word_choice", "major", [at, at + 6], "method", "way"))
        r = service.check(None, USER, iid, {**self.DAILY, "text": text, "client_check_id": CID.format(2)})
        assert scenario.rc.calls[0]["revised_sentence"] == text
        assert scenario.rc.calls[0]["source_text"] == "这是一个在实践中学习的好方法。"
        assert r["result"] == "still_flagged" and r["reason"] == "new_error"
        assert r["where"] == {"start": at, "end": at + 6, "text": "method", "point": False}
        assert r["closed"] is False and r["checks_used"] == 1

    def test_the_same_mistaken_sentence_typed_again_is_unchanged_and_costs_nothing(self, scenario):
        steps = self._due(scenario)
        iid = steps[0]["item_id"]
        service.open_item(None, USER, iid, self.DAILY)
        r = service.check(None, USER, iid, {**self.DAILY, "text": "It's a sick way to learn by doing.",
                                            "client_check_id": CID.format(3)})
        assert r["result"] == "unchanged" and r["checks_used"] == 0 and scenario.rc.calls == []


# ---------------------------------------------------------------------------
# Lock-in drill after "Show answer" (tech 18)
# ---------------------------------------------------------------------------

WEIGHTS = {"minor": 1, "major": 5, "critical": 25}
DRILL_KEYS = {"trigger", "copies", "copy_text", "copy_marks", "rounds", "full", "prompt_l1", "full_checks",
              "gap_misses"}
DAILY = {"surface": "daily_practice"}
FROZEN = ("outcome", "queue_status", "due_on", "failed_sittings", "hinted_sittings", "answer_reason",
          "hint_level", "max_hint_level", "queued_at", "not_before", "expires_at", "checks_used", "n_checks",
          "last_text", "sitting", "sitting_open")


def has_key(obj, key):
    if isinstance(obj, dict):
        return key in obj or any(has_key(v, key) for v in obj.values())
    if isinstance(obj, (list, tuple)):
        return any(has_key(v, key) for v in obj)
    return False


def minor_rows(n):
    """``n`` minor errors in sentence 0 (and no other error)."""
    base = error_rows()[0]
    rows = []
    for k in range(n):
        rows.append({**base, "id": 201 + k, "severity": "minor", "subtype": f"minor_{k}",
                     "span_reproduction": [k, k + 1]})
    return rows


@pytest.fixture
def weights(monkeypatch):
    monkeypatch.setattr(service, "_severity_weights", lambda db: dict(WEIGHTS))


class TestDrillPayload:
    """18.1 / 18.1a / 18.9: who gets a drill, and what the payload carries."""

    def reveal(self, scenario, index=0, reason="asked", rows=None, surface=None):
        submit(scenario, rows)
        iid = _items(scenario)[index]["id"]
        return iid, service.reveal(None, USER, iid, body(reason=reason))

    def test_asked_reveal_returns_the_whole_payload(self, scenario, weights):
        iid, r = self.reveal(scenario)
        d = r["drill"]
        assert set(d) == DRILL_KEYS
        assert d["trigger"] == "asked" and d["copies"] == 5 and d["full_checks"] == 2 and d["gap_misses"] == 2
        assert d["copy_text"] == "It's a great way to learn by doing." == r["answer"]["answer_sentence"]
        assert d["copy_marks"] == r["answer"]["answer_marks"] == [[7, 12]]
        assert d["full"] == "retranslate" and d["prompt_l1"] == L1_SENTENCES[0]
        assert [x["share"] for x in d["rounds"]] == [0.3, 0.5, 0.7] and len(d["rounds"]) == 3
        for rd in d["rounds"]:
            assert set(rd) == {"share", "gaps", "retry_gaps"}
            for gaps in (rd["gaps"], rd["retry_gaps"]):
                assert gaps and all(0 <= a < b <= len(d["copy_text"]) for a, b in gaps)
                assert any(a < 12 and 7 < b for a, b in gaps)          # the changed phrase is always practised
        assert set(r) == {"item_id", "closed", "outcome", "answer", "back_later", "drill", "attempts"}

    def test_the_same_reveal_again_is_idempotent_and_carries_the_same_drill(self, scenario, weights):
        iid, first = self.reveal(scenario)
        again = service.reveal(None, USER, iid, body(reason="asked"))
        assert again["drill"] == first["drill"]
        assert scenario.store.kinds(iid).count("answer_shown") == 1

    def test_an_example_payload(self, scenario, weights):
        _, r = self.reveal(scenario, index=1)
        print(json.dumps(r["drill"], ensure_ascii=False))
        assert r["drill"]["trigger"] == "asked" and r["drill"]["copy_text"] == "You can make many things with it."

    def test_without_a_sentence_level_prompt_the_full_phase_is_a_recall(self, scenario, weights):
        scenario.store.l1 = {}
        _, r = self.reveal(scenario)
        assert r["drill"]["full"] == "recall" and r["drill"]["prompt_l1"] is None

    def test_whole_sentence_correction_has_no_marks_and_still_a_drill(self, scenario, weights):
        rows = error_rows()
        rows[0]["correction_source"] = "reference_sentence"
        _, r = self.reveal(scenario, rows=rows)
        assert r["drill"]["copy_marks"] == [] and r["drill"]["rounds"]

    def test_auto_cap_check_returns_a_drill_trigger_auto_cap(self, scenario, weights, monkeypatch):
        monkeypatch.setattr(settings, "DT_REPAIR_CHECK_CAP_PASS", 1)
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        scenario.rc.ok(rc_err("register", "major", [7, 11], "cool", "great"))
        r = service.check(None, USER, iid, body(text="It's a cool way to learn by doing.",
                                                client_check_id=CID.format(1)))
        assert r["auto_reveal"] and r["drill"]["trigger"] == "auto_cap" and set(r["drill"]) == DRILL_KEYS
        # a lost response re-sent gets the same drill
        again = service.check(None, USER, iid, body(text="It's a cool way to learn by doing.",
                                                    client_check_id=CID.format(1)))
        assert again["drill"] == r["drill"]

    def test_an_auto_cap_drill_whatever_the_severity(self, scenario, weights, monkeypatch):
        monkeypatch.setattr(settings, "DT_REPAIR_CHECK_CAP_PASS", 1)
        submit(scenario, minor_rows(1))
        iid = _items(scenario)[0]["id"]
        scenario.rc.ok(rc_err("minor_0", "minor", [0, 1], "I", "It"))
        r = service.check(None, USER, iid, body(text="X's a sick way to learn by doing.",
                                                client_check_id=CID.format(1)))
        assert r["drill"]["trigger"] == "auto_cap"

    def test_a_non_closing_check_has_no_drill_key(self, scenario, weights):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        scenario.rc.ok(rc_err("register", "major", [7, 11], "cool", "great"))
        r = service.check(None, USER, iid, body(text="It's a cool way to learn by doing.",
                                                client_check_id=CID.format(1)))
        assert not r["closed"] and "drill" not in r
        assert "drill" not in service.check(None, USER, iid, body(text="It's a cool way to learn by doing.",
                                                                  client_check_id=CID.format(1)))

    @pytest.mark.parametrize("how", ["fixed", "no_issue", "budget"])
    def test_other_closing_checks_have_no_drill_key(self, scenario, weights, monkeypatch, how):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        text = {"fixed": "It's a great way to learn by doing.", "no_issue": "It's a fine way to learn by doing.",
                "budget": "It's a fine way."}[how]
        if how == "no_issue":
            scenario.rc.ok()
        if how == "budget":
            monkeypatch.setattr(budget, "recheck_allowed", lambda db, u: False)
        r = service.check(None, USER, iid, body(text=text, client_check_id=CID.format(1)))
        assert r["closed"] and "drill" not in r

    def test_grader_failed_and_budget_reveals_get_no_drill(self, scenario, weights, monkeypatch):
        iid, r = self.reveal(scenario, reason="grader_failed")
        assert r["drill"] is None and r["outcome"] == "answer_shown"
        second = _items(scenario)[1]["id"]
        monkeypatch.setattr(budget, "recheck_allowed", lambda db, u: False)
        service.check(None, USER, second, body(text="You can make.", client_check_id=CID.format(1)))
        again = service.reveal(None, USER, second, body(reason="asked"))
        assert scenario.store.items[second]["answer_reason"] == "budget" and again["drill"] is None

    def test_disputed_gets_no_drill(self, scenario, weights):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        service.dispute(None, USER, iid, body())
        r = service.reveal(None, USER, iid, body(reason="asked"))
        assert r["outcome"] == "disputed" and r["drill"] is None

    def test_self_repaired_and_alternative_get_no_drill(self, scenario, weights):
        submit(scenario)
        first, second = [i["id"] for i in _items(scenario)]
        service.check(None, USER, first, body(text="It's a great way to learn by doing.",
                                              client_check_id=CID.format(1)))
        scenario.rc.ok()
        service.check(None, USER, second, body(text="You can make many things using it.",
                                               client_check_id=CID.format(2)))
        for iid, outcome in ((first, "self_repaired"), (second, "repaired_alternative")):
            r = service.reveal(None, USER, iid, body(reason="asked"))
            assert r["outcome"] == outcome and r["drill"] is None

    def test_a_self_repair_after_the_what_kind_and_clue_hints_gets_none(self, scenario, weights):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        for level in (1, 2, 3):
            service.next_hint(None, USER, iid, body(expected_level=level))
        r = service.check(None, USER, iid, body(text="It's a great way to learn by doing.",
                                                client_check_id=CID.format(1)))
        assert r["outcome"] == "self_repaired" and "drill" not in r
        assert service.reveal(None, USER, iid, body(reason="asked"))["drill"] is None

    def test_unsure_steps_get_no_drill_whatever_the_reason(self, scenario, weights):
        rows = error_rows()
        rows[0]["confidence"] = 0.3
        rows[0]["severity"] = "critical"
        submit(scenario, rows)
        iid = _items(scenario)[0]["id"]
        assert scenario.store.items[iid]["step_kind"] == "unsure"
        assert service.reveal(None, USER, iid, body(reason="asked"))["drill"] is None

    def test_unsure_step_revealed_directly_gets_no_drill(self, scenario, weights):
        rows = error_rows()
        rows[0].update(confidence=0.3, severity="critical")
        submit(scenario, rows)
        iid = _items(scenario)[0]["id"]
        assert service.reveal(None, USER, iid, body(reason="direct"))["drill"] is None

    def test_a_direct_answer_with_one_major_is_low_graded(self, scenario, weights):
        _, r = self.reveal(scenario, reason="direct")
        assert r["outcome"] == "shown_directly" and r["drill"]["trigger"] == "low_grade"

    def test_a_direct_answer_with_one_critical_is_low_graded(self, scenario, weights):
        _, r = self.reveal(scenario, index=1, reason="direct")
        assert r["drill"]["trigger"] == "low_grade"

    def test_a_direct_answer_with_one_minor_is_not(self, scenario, weights):
        _, r = self.reveal(scenario, reason="direct", rows=minor_rows(1))
        assert r["outcome"] == "shown_directly" and r["drill"] is None

    @pytest.mark.parametrize("n,trigger", [(4, None), (5, "low_grade")])
    def test_four_minors_are_not_low_five_are(self, scenario, weights, n, trigger):
        _, r = self.reveal(scenario, reason="direct", rows=minor_rows(n))
        assert (r["drill"] or {}).get("trigger") == trigger

    def test_low_confidence_errors_do_not_add_to_the_penalty(self, scenario, weights):
        rows = minor_rows(1)
        rows.append({**error_rows()[0], "id": 301, "severity": "major", "subtype": "x", "confidence": 0.3,
                     "span_reproduction": [10, 12]})
        _, r = self.reveal(scenario, reason="direct", rows=rows)
        # the major is below 0.45 (adds nothing) and the one minor is 1 < 5
        assert r["drill"] is None

    def test_the_low_penalty_threshold_is_a_setting(self, scenario, weights, monkeypatch):
        monkeypatch.setattr(settings, "DT_REPAIR_DRILL_LOW_PENALTY", 26)
        _, r = self.reveal(scenario, index=1, reason="direct")      # one critical = 25 < 26
        assert r["drill"] is None

    def test_without_rubric_weights_a_direct_answer_is_never_low_graded(self, scenario, monkeypatch):
        monkeypatch.setattr(service, "_severity_weights", lambda db: None)
        _, r = self.reveal(scenario, reason="direct")
        assert r["drill"] is None
        _, asked = self.reveal(scenario, index=1)
        assert asked["drill"]["trigger"] == "asked"      # the asked trigger needs no weights

    def test_the_weights_come_from_the_active_rubric(self, monkeypatch):
        from services.dual_translation import grader_cascade
        cfg = {"severity_weights": {"minor": 2, "major": 9, "critical": 40},
               "understandability_weights": {"minor": 1, "major": 2, "critical": 3},
               "band_thresholds": {"accuracy": [1, 2, 3], "fidelity": [1, 2, 3], "understandability": [1, 2, 3]}}
        monkeypatch.setattr(grader_cascade, "get_active_rubric", lambda db: cfg)
        assert service._severity_weights(object()) == {"minor": 2, "major": 9, "critical": 40}
        monkeypatch.setattr(grader_cascade, "get_active_rubric", lambda db: {})
        assert service._severity_weights(object()) is None

    # -- entry points, no cap --------------------------------------------------

    def test_every_reveal_gets_a_drill_there_is_no_cap(self, scenario, weights):
        submit(scenario)
        first, second = [i["id"] for i in _items(scenario)]
        for iid in (first, second):
            assert service.reveal(None, USER, iid, body(reason="asked"))["drill"]["trigger"] == "asked"
        for iid in (first, second):
            service.reveal(None, USER, iid, body(reason="asked"))      # and again: idempotent, same drill
        assert [service.reveal(None, USER, i, body(reason="asked"))["drill"] is not None
                for i in (first, second)] == [True, True]

    def _due(self, scenario):
        submit(scenario)
        for iid in [i["id"] for i in _items(scenario)]:
            service.reveal(None, USER, iid, body(reason="asked"))
        service.finish(None, USER, 501, {"closed_early": False})
        scenario.clock.now = NOW + timedelta(days=1, hours=1)
        return {s["sentence_index"]: s["item_id"] for s in service.practice_due(None, USER, 2)["items"]}

    def test_daily_practice_asked_reveal(self, scenario, weights):
        ids = self._due(scenario)
        service.open_item(None, USER, ids[0], DAILY)
        r = service.reveal(None, USER, ids[0], {**DAILY, "reason": "asked"})
        assert r["drill"]["trigger"] == "asked" and set(r["drill"]) == DRILL_KEYS
        assert r["drill"]["full"] == "retranslate"
        again = service.reveal(None, USER, ids[0], {**DAILY, "reason": "asked"})
        assert again["drill"] == r["drill"]                             # from the episode_closed event

    def test_daily_practice_again_and_again_has_no_cap(self, scenario, weights):
        ids = self._due(scenario)
        for _ in range(3):
            service.open_item(None, USER, ids[0], DAILY)
            r = service.reveal(None, USER, ids[0], {**DAILY, "reason": "asked"})
            assert r["drill"]["trigger"] == "asked"
            scenario.store.items[ids[0]].update(queue_status="due", due_on="2026-11-15", not_before=None)
            scenario.clock.now += timedelta(days=1, hours=1)

    def test_daily_practice_auto_cap(self, scenario, weights, monkeypatch):
        ids = self._due(scenario)
        monkeypatch.setattr(settings, "DT_REPAIR_CHECK_CAP_DAILY", 1)
        service.open_item(None, USER, ids[0], DAILY)
        scenario.rc.ok(rc_err("register", "major", [5, 9], "cool", "great"))
        r = service.check(None, USER, ids[0], {**DAILY, "text": "It is a cool way to learn.",
                                               "client_check_id": CID.format(1)})
        assert r["auto_reveal"] and r["drill"]["trigger"] == "auto_cap"

    def test_daily_practice_direct_low_grade(self, scenario, weights):
        ids = self._due(scenario)
        service.open_item(None, USER, ids[2], DAILY)
        r = service.reveal(None, USER, ids[2], {**DAILY, "reason": "direct"})
        assert r["outcome"] == "shown_directly" and r["drill"]["trigger"] == "low_grade"

    def test_the_drill_seed_follows_the_sitting(self, scenario, weights):
        ids = self._due(scenario)
        pass_drill = service.reveal(None, USER, ids[0], body(reason="asked"))["drill"]
        service.open_item(None, USER, ids[0], DAILY)
        daily = service.reveal(None, USER, ids[0], {**DAILY, "reason": "asked"})["drill"]
        assert pass_drill["copy_text"] == daily["copy_text"]
        assert scenario.store.items[ids[0]]["sitting"] == 1

    # -- nothing before the reveal ---------------------------------------------

    def test_no_pre_reveal_response_has_a_drill_or_the_answer(self, scenario, weights):
        resp = submit(scenario)
        iid = _items(scenario)[0]["id"]
        scenario.rc.ok(rc_err("register", "major", [7, 11], "cool", "great"))
        responses = [resp, service.get_session(None, USER, 9001),
                     service.open_item(None, USER, iid, body())]
        for lvl in (1, 2, 3):
            responses.append(service.next_hint(None, USER, iid, body(expected_level=lvl)))
        responses.append(service.check(None, USER, iid, body(text="It's a cool way to learn by doing.",
                                                             client_check_id=CID.format(1))))
        for r in responses:
            assert not has_key(r, "drill")
            assert_no_secrets(r)
        service.finish(None, USER, 501, {"closed_early": False})
        scenario.clock.now = NOW + timedelta(days=1, hours=1)
        daily = service.practice_due(None, USER, 2)
        assert daily["items"] and not has_key(daily, "drill")
        assert_no_secrets(daily)
        assert not has_key(service.open_item(None, USER, daily["items"][0]["item_id"], DAILY), "drill")
        assert not has_key(service.practice_summary(None, USER, 2), "drill")

    def test_the_session_payload_of_a_closed_step_has_no_drill_either(self, scenario, weights):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        service.reveal(None, USER, iid, body(reason="asked"))
        assert not has_key(service.get_session(None, USER, 9001), "drill")

    # -- the schedule is untouched ---------------------------------------------

    @staticmethod
    def _run_flow(sc):
        submit(sc)
        first, second = [i["id"] for i in _items(sc)]
        out = [service.reveal(None, USER, first, body(reason="asked")),
               service.reveal(None, USER, second, body(reason="direct"))]
        service.finish(None, USER, 501, {"closed_early": False})
        sc.clock.now = NOW + timedelta(days=1, hours=1)
        service.open_item(None, USER, first, DAILY)
        out.append(service.reveal(None, USER, first, {**DAILY, "reason": "asked"}))
        state = [{k: i.get(k) for k in FROZEN} for i in sorted(sc.store.items.values(), key=lambda i: i["id"])]
        events = [(e["item_id"], e["kind"], e.get("result_detail")) for e in sc.store.events]
        return out, state, events

    def test_outcome_queue_and_due_are_deterministic_with_the_drill(self, scenario, weights, monkeypatch):
        # Building the drill is read-only: the same flow on a fresh store lands
        # on identical item state, events and responses.
        first, state_first, events_first = self._run_flow(scenario)
        assert all(r["drill"] for r in first)
        fresh = FakeStore()
        fresh.install(monkeypatch)
        scenario.store = fresh
        scenario.clock.now = NOW
        second, state_second, events_second = self._run_flow(scenario)
        assert state_first == state_second and events_first == events_second
        assert first == second
        assert any(s["queue_status"] == "due" for s in state_first)

    def test_building_the_drill_writes_nothing(self, scenario, weights):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        service.reveal(None, USER, iid, body(reason="asked"))
        before = (json.dumps(scenario.store.items, sort_keys=True), list(scenario.store.events))
        service.reveal(None, USER, iid, body(reason="asked"))
        assert (json.dumps(scenario.store.items, sort_keys=True), list(scenario.store.events)) == before

    def test_a_fault_while_building_the_drill_never_fails_the_reveal(self, scenario, weights, monkeypatch):
        monkeypatch.setattr(service.drill, "plan_rounds", lambda *a, **k: 1 / 0)
        _, r = self.reveal(scenario)
        assert r["closed"] and r["answer"]["answer_sentence"] and r["drill"] is None


class TestDrillSettings:
    def test_defaults(self):
        assert settings.DT_REPAIR_DRILL_COPIES == 5
        assert settings.DT_REPAIR_DRILL_GAP_SHARES == (0.3, 0.5, 0.7)
        assert settings.DT_REPAIR_DRILL_GAP_MISSES == 2
        assert settings.DT_REPAIR_DRILL_FULL_CHECKS == 2
        assert settings.DT_REPAIR_DRILL_LOW_PENALTY == 5

    def test_read_like_the_other_settings(self, monkeypatch):
        import importlib
        env = {"DT_REPAIR_DRILL_COPIES": "3", "DT_REPAIR_DRILL_GAP_SHARES": "0.2, 0.9",
               "DT_REPAIR_DRILL_GAP_MISSES": "4", "DT_REPAIR_DRILL_FULL_CHECKS": "1",
               "DT_REPAIR_DRILL_LOW_PENALTY": "25"}
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        try:
            importlib.reload(settings)
            assert settings.DT_REPAIR_DRILL_COPIES == 3
            assert settings.DT_REPAIR_DRILL_GAP_SHARES == (0.2, 0.9)
            assert (settings.DT_REPAIR_DRILL_GAP_MISSES, settings.DT_REPAIR_DRILL_FULL_CHECKS,
                    settings.DT_REPAIR_DRILL_LOW_PENALTY) == (4, 1, 25)
        finally:
            monkeypatch.undo()
            importlib.reload(settings)
        assert settings.DT_REPAIR_DRILL_COPIES == 5

    @pytest.mark.parametrize("raw", ["", "a,b", "0.5,x", "0,0.5", "1.5", "-0.2", "0.3;0.5"])
    def test_invalid_shares_fall_back_to_the_default(self, monkeypatch, raw):
        import importlib
        monkeypatch.setenv("DT_REPAIR_DRILL_GAP_SHARES", raw)
        monkeypatch.setenv("DT_REPAIR_DRILL_COPIES", "many")
        monkeypatch.setenv("DT_REPAIR_DRILL_LOW_PENALTY", "")
        try:
            importlib.reload(settings)
            assert settings.DT_REPAIR_DRILL_GAP_SHARES == (0.3, 0.5, 0.7)
            assert settings.DT_REPAIR_DRILL_COPIES == 5 and settings.DT_REPAIR_DRILL_LOW_PENALTY == 5
        finally:
            monkeypatch.undo()
            importlib.reload(settings)


def drill_body(text, surface="repair_pass", **kw):
    return {"surface": surface, "text": text, **kw}


def finish_body(cid=1, **kw):
    out = {"surface": "repair_pass", "client_check_id": CID.format(cid), "ended": "completed", "copies_done": 5,
           "copy_misses": 2, "rounds": [{"round": 1, "gaps": 2, "misses": 1, "shown": 0, "repeated": False},
                                        {"round": 2, "gaps": 3, "misses": 4, "shown": 1, "repeated": True}],
           "full": {"mode": "retranslate", "checks": 1, "result": "fixed"}, "active_ms": 61000}
    out.update(kw)
    return out


class TestDrillCheck:
    """18.4: the full phase's re-check."""

    ORIGINAL = "It's a sick way to learn by doing."
    REFERENCE = "It's a great way to learn by doing."
    STILL = "It's a sick way to learn by doing!!"

    @pytest.fixture
    def shown(self, scenario, weights):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        service.reveal(None, USER, iid, body(reason="asked"))
        scenario.iid = iid
        return scenario

    def check(self, sc, text, **kw):
        return service.drill_check(None, USER, sc.iid, drill_body(text, **kw))

    def snapshot(self, sc):
        item = {k: v for k, v in sc.store.items[sc.iid].items() if k != "active"}
        return json.dumps(item, sort_keys=True), list(sc.store.events)

    def test_response_shape(self, shown):
        shown.rc.ok(rc_err("register", "major", [7, 11], "sick", "great"))
        r = self.check(shown, self.STILL)
        assert set(r) == {"item_id", "result", "full_checks_used", "full_checks", "where", "drill_over", "answer"}
        assert r == {"item_id": shown.iid, "result": "still_flagged", "full_checks_used": 1, "full_checks": 2,
                     "where": {"start": 7, "end": 11, "text": "sick", "point": False}, "drill_over": False,
                     "answer": None}

    def test_the_original_sentence_is_unchanged_with_no_call(self, shown):
        r = self.check(shown, "  It's a sick way to\nlearn by doing. ")
        assert r["result"] == "unchanged" and r["full_checks_used"] == 0 and not r["drill_over"]
        assert r["answer"] is None and shown.rc.calls == []

    def test_an_equal_reference_is_fixed_with_no_call(self, shown):
        r = self.check(shown, self.REFERENCE)
        assert r["result"] == "fixed" and r["drill_over"] is True and r["answer"] is None
        assert r["full_checks_used"] == 0 and shown.rc.calls == []
        again = self.check(shown, "\uff29t's a great way to learn by doing.")   # Tier 0 folds full-width forms
        assert again["result"] == "fixed" and shown.rc.calls == []

    def test_tier0_equal_costs_nothing_even_when_the_checks_are_used_up(self, shown):
        shown.store.items[shown.iid]["active"] = {"drill": {"calls": 2, "errors": 0}}
        assert self.check(shown, self.REFERENCE)["result"] == "fixed"
        assert self.check(shown, self.ORIGINAL)["result"] == "unchanged"
        assert shown.rc.calls == []

    def test_a_model_check_that_finds_it_fixed_ends_the_drill_without_the_answer(self, shown):
        shown.rc.ok()
        r = self.check(shown, "It's a great way to learn, by doing.")
        assert r["result"] == "fixed" and r["drill_over"] is True and r["answer"] is None
        assert r["full_checks_used"] == 1 and len(shown.rc.calls) == 1
        assert shown.rc.calls[0]["revised_sentence"] == "It's a great way to learn, by doing."
        assert shown.rc.calls[0]["reference_sentence"] == self.REFERENCE

    def test_another_good_wording_ends_the_drill(self, shown):
        shown.rc.ok()
        r = self.check(shown, "It's a fine way to learn by doing.")
        assert r["result"] == "no_issue_found" and r["drill_over"] is True and r["answer"] is None

    def test_two_still_flagged_checks_then_the_answer_once_more(self, shown):
        shown.rc.ok(rc_err("register", "major", [7, 11], "sick", "great"))
        first = self.check(shown, self.STILL)
        assert first["drill_over"] is False and first["answer"] is None and first["full_checks_used"] == 1
        shown.rc.ok(rc_err("register", "major", [7, 11], "sick", "great"))
        second = self.check(shown, "It's a sick way to learn by doing?")
        assert second["result"] == "still_flagged" and second["drill_over"] is True
        assert second["full_checks_used"] == 2
        assert second["answer"]["answer_sentence"] == self.REFERENCE and second["answer"]["heading"] == "compare"
        assert len(shown.rc.calls) == 2

    def test_never_more_than_the_allowed_model_checks(self, shown):
        for n in range(2):
            shown.rc.ok(rc_err("register", "major", [7, 11], "sick", "great"))
            self.check(shown, f"It's a sick way to learn by doing{'!' * (n + 1)}")
        shown.rc.ok()                                       # would be a third call: must not be made
        r = self.check(shown, "It's a fine way to learn by doing.")
        assert r["result"] == "budget_exhausted" and r["drill_over"] is True and r["answer"]
        assert len(shown.rc.calls) == 2 and len(shown.rc.script) == 1

    def test_the_setting_sets_the_number_of_checks(self, shown, monkeypatch):
        monkeypatch.setattr(settings, "DT_REPAIR_DRILL_FULL_CHECKS", 3)
        for n in range(2):
            shown.rc.ok(rc_err("register", "major", [7, 11], "sick", "great"))
            r = self.check(shown, f"It's a sick way to learn by doing{'!' * (n + 1)}")
            assert r["drill_over"] is False and r["full_checks"] == 3
        shown.rc.ok(rc_err("register", "major", [7, 11], "sick", "great"))
        assert self.check(shown, "It's a sick way to learn by doing...")["drill_over"] is True

    def test_the_daily_allowance_ends_the_drill_with_the_answer(self, shown, monkeypatch):
        monkeypatch.setattr(budget, "recheck_allowed", lambda db, u: False)
        r = self.check(shown, "It's a fine way to learn by doing.")
        assert r["result"] == "budget_exhausted" and r["drill_over"] is True
        assert r["answer"]["answer_sentence"] == self.REFERENCE and shown.rc.calls == []

    def test_a_second_consecutive_error_ends_the_drill_without_the_answer(self, shown, monkeypatch):
        monkeypatch.setattr(settings, "DT_REPAIR_DRILL_FULL_CHECKS", 5)
        shown.rc.fail("timeout")
        first = self.check(shown, "It's a fine way to learn by doing.")
        assert first["result"] == "error" and first["drill_over"] is False and first["answer"] is None
        shown.rc.fail("malformed")
        second = self.check(shown, "It's a fine way to learn by doing.")
        assert second["result"] == "error" and second["drill_over"] is True and second["answer"] is None

    def test_an_error_between_good_results_is_not_consecutive(self, shown, monkeypatch):
        monkeypatch.setattr(settings, "DT_REPAIR_DRILL_FULL_CHECKS", 5)
        shown.rc.fail("timeout")
        assert self.check(shown, "It's a fine way to learn by doing.")["drill_over"] is False
        shown.rc.ok(rc_err("register", "major", [7, 11], "sick", "great"))
        assert self.check(shown, self.STILL)["drill_over"] is False
        shown.rc.fail("timeout")
        assert self.check(shown, "It's a fine way to learn by doing.")["drill_over"] is False

    def test_errors_use_up_the_model_checks_too(self, shown):
        shown.rc.fail("timeout")
        assert self.check(shown, "It's a fine way to learn by doing.")["drill_over"] is False
        shown.rc.fail("timeout")
        assert self.check(shown, "It's a fine way to learn by doing.")["drill_over"] is True   # also the second error
        assert len(shown.rc.calls) == 2

    def test_a_failed_drill_check_stores_its_reason(self, shown):
        shown.rc.fail("timeout")
        shown.rc.script[-1].update(error="timeout: APITimeoutError: Request timed out.")
        self.check(shown, "It's a fine way to learn by doing.")
        (row,) = shown.store.grading_calls
        assert row["flow"] == "repair_recheck" and row["error"].startswith("timeout: ")

    def test_a_drill_check_writes_no_row_and_changes_nothing_on_the_item(self, shown):
        before = self.snapshot(shown)
        shown.rc.ok(rc_err("register", "major", [7, 11], "sick", "great"))
        self.check(shown, self.STILL)
        shown.rc.ok()
        self.check(shown, "It's a fine way to learn by doing.")
        self.check(shown, self.ORIGINAL)
        self.check(shown, self.REFERENCE)
        assert self.snapshot(shown) == before
        item = shown.store.items[shown.iid]
        assert item["outcome"] == "answer_shown" and item["queue_status"] == "due" and not item["check_lock_until"]
        assert shown.iid not in shown.store.lock_held

    def test_the_counter_is_not_leaked_to_the_learner(self, shown):
        shown.rc.ok(rc_err("register", "major", [7, 11], "sick", "great"))
        self.check(shown, self.STILL)
        assert shown.store.items[shown.iid]["active"]["drill"] == {"calls": 1, "errors": 0}
        assert not has_key(service.get_session(None, USER, 9001), "drill")

    def test_check_in_progress(self, shown):
        shown.store.lock_held.add(shown.iid)
        with pytest.raises(service.RepairError) as e:
            self.check(shown, self.STILL)
        assert e.value.status == 409 and e.value.code == "CHECK_IN_PROGRESS" and shown.rc.calls == []
        shown.store.lock_held.clear()

    def test_the_lock_is_released_after_a_failure(self, shown, monkeypatch):
        monkeypatch.setattr(recheck, "recheck_sentence", lambda db, **kw: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            self.check(shown, self.STILL)
        assert shown.iid not in shown.store.lock_held

    @pytest.mark.parametrize("text,code", [("", "BAD_REQUEST"), ("  ", "BAD_REQUEST"), (7, "BAD_REQUEST"),
                                           ("x" * 401, "TEXT_TOO_LONG"), ("y" * 120, "TEXT_TOO_LONG")])
    def test_text_validation(self, shown, text, code):
        with pytest.raises(service.RepairError) as e:
            self.check(shown, text)
        assert e.value.status == 400 and e.value.code == code and shown.rc.calls == []

    def test_bad_surface(self, shown):
        with pytest.raises(service.RepairError) as e:
            service.drill_check(None, USER, shown.iid, {"surface": "nope", "text": "abc"})
        assert e.value.status == 400

    def test_no_drill_for_an_open_item(self, scenario, weights):
        submit(scenario)
        with pytest.raises(service.RepairError) as e:
            service.drill_check(None, USER, _items(scenario)[0]["id"], drill_body("It's a fine way."))
        assert e.value.status == 409 and e.value.code == "NO_DRILL"

    @pytest.mark.parametrize("how", ["self_repaired", "disputed", "grader_failed", "direct_minor"])
    def test_no_drill_for_an_item_that_would_not_have_one(self, scenario, weights, monkeypatch, how):
        rows = minor_rows(1) if how == "direct_minor" else None
        submit(scenario, rows)
        iid = _items(scenario)[0]["id"]
        if how == "self_repaired":
            service.check(None, USER, iid, body(text=self.REFERENCE, client_check_id=CID.format(1)))
        elif how == "disputed":
            service.dispute(None, USER, iid, body())
        elif how == "grader_failed":
            service.reveal(None, USER, iid, body(reason="grader_failed"))
        elif how == "direct_minor":
            service.reveal(None, USER, iid, body(reason="direct"))
        with pytest.raises(service.RepairError) as e:
            service.drill_check(None, USER, iid, drill_body("It's a fine way to learn by doing."))
        assert e.value.status == 409 and e.value.code == "NO_DRILL" and scenario.rc.calls == []

    def test_a_direct_low_graded_item_has_a_drill_check(self, scenario, weights):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        service.reveal(None, USER, iid, body(reason="direct"))
        assert service.drill_check(None, USER, iid, drill_body(self.REFERENCE))["result"] == "fixed"

    def test_not_owner_and_not_found(self, shown):
        with pytest.raises(service.RepairError) as e:
            service.drill_check(None, OTHER, shown.iid, drill_body("abc"))
        assert e.value.status == 403
        with pytest.raises(service.RepairError) as e:
            service.drill_check(None, USER, 1, drill_body("abc"))
        assert e.value.status == 404

    def test_daily_practice_drill_check(self, scenario, weights):
        submit(scenario)
        for iid in [i["id"] for i in _items(scenario)]:
            service.reveal(None, USER, iid, body(reason="asked"))
        service.finish(None, USER, 501, {"closed_early": False})
        scenario.clock.now = NOW + timedelta(days=1, hours=1)
        iid = _items(scenario)[0]["id"]
        scenario.iid = iid
        with pytest.raises(service.RepairError) as e:           # a daily sitting not open: nothing to drill
            service.drill_check(None, USER, iid, drill_body(self.STILL, surface="daily_practice"))
        assert e.value.code == "NO_DRILL"
        service.open_item(None, USER, iid, DAILY)
        with pytest.raises(service.RepairError) as e:           # open sitting: not yet
            service.drill_check(None, USER, iid, drill_body(self.STILL, surface="daily_practice"))
        assert e.value.code == "NO_DRILL"
        service.reveal(None, USER, iid, {**DAILY, "reason": "asked"})
        before = self.snapshot(scenario)
        scenario.rc.ok(rc_err("register", "major", [7, 11], "sick", "great"))
        r = service.drill_check(None, USER, iid, drill_body(self.STILL, surface="daily_practice"))
        assert r["result"] == "still_flagged" and r["full_checks_used"] == 1
        assert service.drill_check(None, USER, iid, drill_body(self.REFERENCE, surface="daily_practice"))["result"] == "fixed"
        assert self.snapshot(scenario) == before
        # a new sitting starts the next drill from zero
        scenario.store.items[iid].update(queue_status="due", due_on="2026-11-15", not_before=None)
        scenario.clock.now += timedelta(days=2)
        service.open_item(None, USER, iid, DAILY)
        service.reveal(None, USER, iid, {**DAILY, "reason": "asked"})
        assert service._drill_state(scenario.store.items[iid]) == {"calls": 0, "errors": 0}


class TestDrillFinish:
    """18.5: one drill_finished event, never anything else."""

    @pytest.fixture
    def shown(self, scenario, weights):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        service.reveal(None, USER, iid, body(reason="asked"))
        scenario.iid = iid
        return scenario

    def finish(self, sc, **kw):
        return service.drill_finish(None, USER, sc.iid, finish_body(**kw))

    @staticmethod
    def drill_events(sc):
        return [e for e in sc.store.events if e["kind"] == "drill_finished"]

    def test_writes_exactly_one_row(self, shown):
        r = self.finish(shown, text=None)
        assert r == {"item_id": shown.iid, "recorded": True}
        [ev] = self.drill_events(shown)
        item = shown.store.items[shown.iid]
        assert ev["item_id"] == shown.iid and ev["user_id"] == USER and ev["surface"] == "repair_pass"
        assert ev["kind"] == "drill_finished" and ev["hint_level"] == 4 and ev["sitting"] == 0
        assert ev["client_check_id"] == CID.format(1) and ev["result"] == "fixed" and "text" not in ev
        assert ev["result_detail"] == {
            "trigger": "asked", "ended": "completed", "copies_done": 5, "copy_misses": 2,
            "rounds": [{"round": 1, "gaps": 2, "misses": 1, "shown": 0, "repeated": False},
                       {"round": 2, "gaps": 3, "misses": 4, "shown": 1, "repeated": True}],
            "full": {"mode": "retranslate", "checks": 1, "result": "fixed"}, "active_ms": 61000}
        assert item["outcome"] == "answer_shown"

    def test_idempotent_on_client_check_id(self, shown):
        self.finish(shown)
        again = self.finish(shown, copies_done=1)
        assert again == {"item_id": shown.iid, "recorded": True} and len(self.drill_events(shown)) == 1
        again = self.finish(shown, cid=2)                  # a different key on the same drill: still one row
        assert again == {"item_id": shown.iid, "recorded": True} and len(self.drill_events(shown)) == 1

    def test_a_non_finite_time_is_ignored_not_a_500(self, shown):
        r = self.finish(shown, active_ms=float("nan"))
        assert r["recorded"] is True
        [ev] = self.drill_events(shown)
        assert ev["result_detail"]["active_ms"] in (None, 0)

    def test_the_pass_surface_is_refused_while_a_daily_sitting_is_open(self, shown):
        shown.store.items[shown.iid]["sitting_open"] = True
        with pytest.raises(service.RepairError) as e:
            self.finish(shown)
        assert e.value.code == "NO_DRILL"
        with pytest.raises(service.RepairError) as e:
            service.drill_check(None, USER, shown.iid, drill_body("whatever it is"))
        assert e.value.code == "NO_DRILL"
        assert self.drill_events(shown) == []

    def test_a_race_on_the_unique_key_is_still_success(self, shown, monkeypatch):
        real = shown.store.get_check_event
        monkeypatch.setattr(store, "get_check_event", lambda db, i, c: None)   # the first read misses
        self.finish(shown)
        monkeypatch.setattr(store, "get_check_event", real)
        monkeypatch.setattr(store, "get_check_event", lambda db, i, c: None)
        r = self.finish(shown)                                # the insert hits the unique index
        assert r["recorded"] is True and len(self.drill_events(shown)) == 1

    def test_changes_nothing_else(self, shown):
        items_before = json.dumps(shown.store.items, sort_keys=True)
        sessions_before = json.dumps(shown.store.sessions, sort_keys=True)
        events_before = len(shown.store.events)
        self.finish(shown)
        assert json.dumps(shown.store.items, sort_keys=True) == items_before
        assert json.dumps(shown.store.sessions, sort_keys=True) == sessions_before
        assert len(shown.store.events) == events_before + 1 and shown.credits == []

    @pytest.mark.parametrize("result,stored", [("fixed", "fixed"), ("no_issue_found", "no_issue_found"),
                                               ("still_flagged", "still_flagged"), ("error", "error"),
                                               ("unchanged", None), ("budget_exhausted", None), (None, None),
                                               ("Mixed Case!", None), ("x" * 40, None)])
    def test_result_column_only_takes_the_tables_four_values(self, shown, result, stored):
        self.finish(shown, full={"mode": "retranslate", "checks": 0, "result": result})
        ev = self.drill_events(shown)[0]
        assert ev.get("result") == stored

    def test_text_is_the_last_full_phase_text_capped_at_400(self, shown):
        self.finish(shown, full={"mode": "retranslate", "checks": 2, "result": "still_flagged",
                                 "text": "  It's  a\nsick way " + "z" * 600})
        ev = self.drill_events(shown)[0]
        assert len(ev["text"]) == 400 and ev["text"].startswith("It's a sick way z")
        shown.store.events.clear()
        self.finish(shown, cid=2, text="top level text", full={"mode": "recall", "checks": 0, "result": None})
        assert self.drill_events(shown)[0]["text"] == "top level text"

    @pytest.mark.parametrize("ended", ["completed", "full_failed", "full_unchecked", "abandoned"])
    def test_every_ending(self, shown, ended):
        self.finish(shown, ended=ended)
        assert self.drill_events(shown)[0]["result_detail"]["ended"] == ended

    def test_client_values_are_clamped_and_never_refuse_the_learner(self, shown):
        self.finish(shown, copies_done="five", copy_misses=-3, rounds="x", full=[], active_ms=-1)
        d = self.drill_events(shown)[0]["result_detail"]
        assert d["copies_done"] == 0 and d["copy_misses"] == 0 and d["rounds"] == []
        assert d["full"] == {"mode": None, "checks": 0, "result": None} and d["active_ms"] is None
        shown.store.events.clear()
        self.finish(shown, cid=2, copies_done=10 ** 9, rounds=[{"round": 9, "gaps": [1, 2, 3], "misses": 99999,
                                                                "shown": True, "repeated": "yes"}] * 20)
        d = self.drill_events(shown)[0]["result_detail"]
        assert d["copies_done"] == 100 and len(d["rounds"]) == 6
        assert d["rounds"][0] == {"round": 3, "gaps": 3, "misses": 50, "shown": 0, "repeated": False}

    def test_the_trigger_is_the_servers(self, scenario, weights):
        submit(scenario)
        iid = _items(scenario)[0]["id"]
        service.reveal(None, USER, iid, body(reason="direct"))
        service.drill_finish(None, USER, iid, finish_body(trigger="asked"))
        assert [e for e in scenario.store.events if e["kind"] == "drill_finished"][0]["result_detail"]["trigger"] == "low_grade"

    @pytest.mark.parametrize("patch", [{"ended": "nope"}, {"ended": None}, {"client_check_id": "not-a-uuid"},
                                       {"client_check_id": None}, {"surface": "x"}])
    def test_bad_requests(self, shown, patch):
        with pytest.raises(service.RepairError) as e:
            service.drill_finish(None, USER, shown.iid, finish_body(**patch))
        assert e.value.status == 400 and self.drill_events(shown) == []

    def test_no_drill_for_an_open_or_ineligible_item(self, scenario, weights):
        submit(scenario)
        first, second = [i["id"] for i in _items(scenario)]
        with pytest.raises(service.RepairError) as e:
            service.drill_finish(None, USER, first, finish_body())
        assert e.value.status == 409 and e.value.code == "NO_DRILL"
        service.dispute(None, USER, second, body())
        with pytest.raises(service.RepairError) as e:
            service.drill_finish(None, USER, second, finish_body())
        assert e.value.code == "NO_DRILL" and not [e for e in scenario.store.events if e["kind"] == "drill_finished"]

    def test_not_owner(self, shown):
        with pytest.raises(service.RepairError) as e:
            service.drill_finish(None, OTHER, shown.iid, finish_body())
        assert e.value.status == 403

    def test_the_sheet_closed_mid_drill_after_the_pass_finished(self, shown):
        service.finish(None, USER, 501, {"closed_early": True})
        r = self.finish(shown, ended="abandoned")
        assert r["recorded"] is True and self.drill_events(shown)[0]["result_detail"]["ended"] == "abandoned"

    def test_daily_surface(self, scenario, weights):
        submit(scenario)
        for iid in [i["id"] for i in _items(scenario)]:
            service.reveal(None, USER, iid, body(reason="asked"))
        service.finish(None, USER, 501, {"closed_early": False})
        scenario.clock.now = NOW + timedelta(days=1, hours=1)
        iid = _items(scenario)[0]["id"]
        service.open_item(None, USER, iid, DAILY)
        service.reveal(None, USER, iid, {**DAILY, "reason": "asked"})
        service.drill_finish(None, USER, iid, finish_body(surface="daily_practice"))
        ev = [e for e in scenario.store.events if e["kind"] == "drill_finished"][0]
        assert ev["surface"] == "daily_practice" and ev["sitting"] == 1

    # -- a database without migrations/dt_repair_drill_event.sql ---------------

    def test_without_the_migration_finish_succeeds_writes_nothing_and_logs_once(self, shown, caplog):
        shown.store.allowed_kinds.discard("drill_finished")
        caplog.set_level("DEBUG", logger="services.dual_translation.repair.store")
        events_before = list(shown.store.events)
        first = self.finish(shown)
        second = self.finish(shown, cid=2)
        assert first == second == {"item_id": shown.iid, "recorded": False}
        assert shown.store.events == events_before
        warnings = [r for r in caplog.records if r.levelname == "WARNING" and "drill_finished" in r.getMessage()]
        assert len(warnings) == 1 and "dt_repair_drill_event.sql" in warnings[0].getMessage()
        item = shown.store.items[shown.iid]
        assert item["outcome"] == "answer_shown" and item["queue_status"] == "due"

    def test_the_drill_payload_and_check_still_work_without_the_migration(self, shown):
        shown.store.allowed_kinds.discard("drill_finished")
        assert service.reveal(None, USER, shown.iid, body(reason="asked"))["drill"]["trigger"] == "asked"
        assert service.drill_check(None, USER, shown.iid,
                                   drill_body("It's a great way to learn by doing."))["result"] == "fixed"

    def test_another_database_fault_is_also_not_a_500(self, shown, monkeypatch):
        def boom(db, row):
            raise RuntimeError("connection reset")
        monkeypatch.setattr(store, "insert_event", boom)
        assert self.finish(shown) == {"item_id": shown.iid, "recorded": False}

    def test_unknown_kind_detection(self):
        assert store.is_unknown_kind_error(RuntimeError(
            'new row for relation "dt_repair_event" violates check constraint "dt_repair_event_kind_check"'))
        assert store.is_unknown_kind_error(RuntimeError("{'code': '23514', 'message': 'dt_repair_event ...'}"))
        assert not store.is_unknown_kind_error(RuntimeError("connection reset"))
        assert not store.is_unknown_kind_error(RuntimeError("23505 duplicate key dt_repair_event"))
