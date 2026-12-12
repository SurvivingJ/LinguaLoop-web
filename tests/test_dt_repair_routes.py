"""Blueprint dt_repair (tech 4) through the Flask test client, with the
in-memory store of test_dt_repair_service and the re-check boundary patched."""

import json

import pytest

from services.dual_translation.repair import settings
from tests.test_dt_repair_service import (  # noqa: F401
    CID, SECRETS, WEIGHTS, _items, has_key, rc_err, scenario, submit,
)
from web import rate_limits

BASE = "/api/dual-translation/repair"


def j(resp):
    return json.loads(resp.data)


@pytest.fixture
def open_session(scenario):  # noqa: F811  (imported fixture)
    submit(scenario)
    return scenario


def _first(sc):
    return _items(sc)[0]["id"]


def test_happy_path(client, auth_headers, open_session):
    sc = open_session
    iid = _first(sc)
    r = client.get(f"{BASE}/submissions/9001/session", headers=auth_headers)
    assert r.status_code == 200 and j(r)["status"] == "success" and j(r)["session"]["status"] == "open"
    r = client.post(f"{BASE}/items/{iid}/open", headers=auth_headers, json={"surface": "repair_pass"})
    assert r.status_code == 200 and j(r)["step"]["item_id"] == iid
    r = client.post(f"{BASE}/items/{iid}/hint", headers=auth_headers,
                    json={"surface": "repair_pass", "expected_level": 1})
    assert j(r)["hint"]["type"] == "where" and j(r)["where"]["text"] == "sick"
    sc.rc.ok()
    r = client.post(f"{BASE}/items/{iid}/check", headers=auth_headers, json={
        "surface": "repair_pass", "text": "It's a fine way to learn by doing.", "client_check_id": CID.format(1)})
    body = j(r)
    assert set(body) == {"status", "item_id", "result", "reason", "checks_used", "check_cap", "hints_used",
                         "where", "kind", "closed", "outcome", "auto_reveal", "answer", "back_later",
                         "attempts"}
    assert body["result"] == "no_issue_found" and body["answer"]["heading"] == "no_issue"
    second = _items(sc)[1]["id"]
    r = client.post(f"{BASE}/items/{second}/dispute", headers=auth_headers, json={"surface": "repair_pass"})
    assert j(r)["outcome"] == "disputed"
    r = client.post(f"{BASE}/items/{second}/reveal", headers=auth_headers,
                    json={"surface": "repair_pass", "reason": "asked"})
    assert j(r)["outcome"] == "disputed"  # idempotent on a closed item
    r = client.get(f"{BASE}/submissions/9001/result", headers=auth_headers)
    assert r.status_code == 409 and j(r)["error_code"] == "REPAIR_IN_PROGRESS"
    r = client.post(f"{BASE}/sessions/501/finish", headers=auth_headers, json={"closed_early": False})
    assert j(r)["session_status"] == "finished" and j(r)["status"] == "success"
    r = client.get(f"{BASE}/practice/due?language_id=2", headers=auth_headers)
    assert r.status_code == 200 and "items" in j(r) and "total_due" in j(r)
    r = client.get(f"{BASE}/practice/due?language_id=2&ahead=1", headers=auth_headers)
    assert r.status_code == 200 and "items" in j(r)
    r = client.get(f"{BASE}/practice/summary?language_id=2", headers=auth_headers)
    assert r.status_code == 200 and set(j(r)) == {"status", "due", "more"}
    r = client.get(f"{BASE}/practice/summary?language_id=x", headers=auth_headers)
    assert r.status_code == 400


def test_pre_reveal_bodies_have_no_answer(client, auth_headers, open_session):
    iid = _first(open_session)
    bodies = [client.get(f"{BASE}/submissions/9001/session", headers=auth_headers).data,
              client.post(f"{BASE}/items/{iid}/open", headers=auth_headers, json={"surface": "repair_pass"}).data]
    for lvl in (1, 2, 3):
        bodies.append(client.post(f"{BASE}/items/{iid}/hint", headers=auth_headers,
                                  json={"surface": "repair_pass", "expected_level": lvl}).data)
    for raw in bodies:
        text = raw.decode("utf-8")
        for secret in SECRETS:
            assert secret not in json.loads(text).__repr__() and secret not in text


def test_401(client):
    assert client.get(f"{BASE}/submissions/9001/session").status_code == 401


def test_403(client, auth_headers, open_session):
    open_session.store.items[_first(open_session)]["user_id"] = "someone-else"
    r = client.post(f"{BASE}/items/{_first(open_session)}/open", headers=auth_headers,
                    json={"surface": "repair_pass"})
    assert r.status_code == 403 and j(r)["error_code"] == "NOT_OWNER"


def test_404(client, auth_headers, scenario):  # noqa: F811  (imported fixture)
    r = client.post(f"{BASE}/items/1/hint", headers=auth_headers, json={"surface": "repair_pass", "expected_level": 1})
    assert r.status_code == 404 and j(r)["error_code"] == "NOT_FOUND"
    r = client.get(f"{BASE}/submissions/9001/session", headers=auth_headers)
    assert j(r)["error_code"] == "NO_SESSION"


def test_503_when_flag_off(client, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "DT_GUIDED_REPAIR", False)
    for method, path in (("get", "/submissions/1/session"), ("get", "/submissions/1/result"),
                         ("post", "/items/1/open"), ("post", "/items/1/hint"), ("post", "/items/1/check"),
                         ("post", "/items/1/reveal"), ("post", "/items/1/dispute"), ("post", "/items/1/skip"),
                         ("post", "/sessions/1/finish"), ("get", "/practice/due?language_id=2")):
        r = getattr(client, method)(BASE + path, headers=auth_headers, json={} if method == "post" else None)
        assert r.status_code == 503 and j(r)["error_code"] == "REPAIR_DISABLED", path


def test_409_codes(client, auth_headers, open_session):
    sc = open_session
    iid = _first(sc)
    sc.store.lock_held.add(iid)
    r = client.post(f"{BASE}/items/{iid}/check", headers=auth_headers, json={
        "surface": "repair_pass", "text": "It's a cool way.", "client_check_id": CID.format(1)})
    assert r.status_code == 409 and j(r)["error_code"] == "CHECK_IN_PROGRESS"
    sc.store.lock_held.clear()
    second = _items(sc)[1]["id"]
    client.post(f"{BASE}/items/{second}/hint", headers=auth_headers, json={"surface": "repair_pass", "expected_level": 1})
    r = client.post(f"{BASE}/items/{second}/hint", headers=auth_headers, json={"surface": "repair_pass", "expected_level": 2})
    assert j(r)["error_code"] == "NO_MORE_HINTS"
    client.post(f"{BASE}/items/{second}/reveal", headers=auth_headers, json={"surface": "repair_pass", "reason": "asked"})
    r = client.post(f"{BASE}/items/{second}/check", headers=auth_headers, json={
        "surface": "repair_pass", "text": "abc", "client_check_id": CID.format(2)})
    assert j(r)["error_code"] == "ITEM_CLOSED"
    r = client.post(f"{BASE}/items/{iid}/open", headers=auth_headers, json={"surface": "daily_practice"})
    assert j(r)["error_code"] == "NOT_DUE"
    r = client.post(f"{BASE}/items/{iid}/check", headers=auth_headers, json={
        "surface": "daily_practice", "text": "It's a cool way.", "client_check_id": CID.format(3)})
    assert j(r)["error_code"] == "NOT_OPENED"
    client.post(f"{BASE}/sessions/501/finish", headers=auth_headers, json={"closed_early": True})
    r = client.post(f"{BASE}/items/{iid}/open", headers=auth_headers, json={"surface": "repair_pass"})
    assert r.status_code == 409 and j(r)["error_code"] in ("SESSION_CLOSED", "ITEM_CLOSED")


def test_text_too_long_and_bad_request(client, auth_headers, open_session):
    iid = _first(open_session)
    r = client.post(f"{BASE}/items/{iid}/check", headers=auth_headers, json={
        "surface": "repair_pass", "text": "x" * 500, "client_check_id": CID.format(1)})
    assert r.status_code == 400 and j(r)["error_code"] == "TEXT_TOO_LONG"
    r = client.post(f"{BASE}/items/{iid}/check", headers=auth_headers, json={"surface": "nope"})
    assert r.status_code == 400 and j(r)["error_code"] == "BAD_REQUEST"
    r = client.get(f"{BASE}/practice/due?language_id=x", headers=auth_headers)
    assert r.status_code == 400
    r = client.post(f"{BASE}/sessions/501/finish", headers=auth_headers, json={})
    assert r.status_code == 400


def test_rate_limit_entries():
    limits = rate_limits.ENDPOINT_LIMITS
    assert limits["dt_repair.check"][0][0] == "20 per minute; 300 per hour"
    assert limits["dt_repair.hint"][0][0] == "60 per minute"
    assert limits["dt_repair.practice_due"][0][0] == "30 per minute"


def test_endpoint_names_exist(app):
    for name in ("get_session", "get_result", "open_item", "hint", "check", "reveal", "dispute",
                 "skip", "finish", "practice_due"):
        assert f"dt_repair.{name}" in app.view_functions


# ---------------------------------------------------------------------------
# Lock-in drill (tech 18)
# ---------------------------------------------------------------------------

REFERENCE = "It's a great way to learn by doing."


@pytest.fixture
def shown(open_session, monkeypatch):
    """The first step revealed with Show answer: a drill is available."""
    from services.dual_translation.repair import service
    monkeypatch.setattr(service, "_severity_weights", lambda db: dict(WEIGHTS))
    return open_session


def _reveal(client, auth_headers, iid, reason="asked"):
    return client.post(f"{BASE}/items/{iid}/reveal", headers=auth_headers,
                       json={"surface": "repair_pass", "reason": reason})


def _finish_body(**kw):
    return {"surface": "repair_pass", "client_check_id": CID.format(1), "ended": "completed", "copies_done": 5,
            "copy_misses": 0, "rounds": [], "full": {"mode": "retranslate", "checks": 0, "result": "fixed"},
            "active_ms": 1000, **kw}


def test_reveal_carries_the_drill_and_nothing_before_it_does(client, auth_headers, shown):
    iid = _first(shown)
    pre = [client.get(f"{BASE}/submissions/9001/session", headers=auth_headers),
           client.post(f"{BASE}/items/{iid}/open", headers=auth_headers, json={"surface": "repair_pass"}),
           client.post(f"{BASE}/items/{iid}/hint", headers=auth_headers,
                       json={"surface": "repair_pass", "expected_level": 1}),
           client.get(f"{BASE}/practice/due?language_id=2", headers=auth_headers)]
    shown.rc.ok(rc_err("register", "major", [7, 11], "cool", "great"))
    pre.append(client.post(f"{BASE}/items/{iid}/check", headers=auth_headers, json={
        "surface": "repair_pass", "text": "It's a cool way to learn by doing.", "client_check_id": CID.format(1)}))
    for r in pre:
        assert r.status_code == 200 and not has_key(j(r), "drill")
    r = _reveal(client, auth_headers, iid)
    body = j(r)
    assert r.status_code == 200 and set(body) == {"status", "item_id", "closed", "outcome", "answer", "back_later",
                                                  "drill", "attempts"}
    assert body["drill"]["trigger"] == "asked" and body["drill"]["copy_text"] == REFERENCE
    direct = _reveal(client, auth_headers, _items(shown)[1]["id"], reason="grader_failed")
    assert j(direct)["drill"] is None


def test_drill_check_and_finish_happy_path(client, auth_headers, shown):
    iid = _first(shown)
    _reveal(client, auth_headers, iid)
    r = client.post(f"{BASE}/items/{iid}/drill/check", headers=auth_headers,
                    json={"surface": "repair_pass", "text": "It's a sick way to learn by doing."})
    assert r.status_code == 200 and j(r) == {
        "status": "success", "item_id": iid, "result": "unchanged", "full_checks_used": 0, "full_checks": 2,
        "where": None, "drill_over": False, "answer": None}
    r = client.post(f"{BASE}/items/{iid}/drill/check", headers=auth_headers,
                    json={"surface": "repair_pass", "text": REFERENCE})
    assert j(r)["result"] == "fixed" and j(r)["drill_over"] is True and shown.rc.calls == []
    shown.rc.ok(rc_err("register", "major", [7, 11], "sick", "great"))
    r = client.post(f"{BASE}/items/{iid}/drill/check", headers=auth_headers,
                    json={"surface": "repair_pass", "text": "It's a sick way to learn by doing!!"})
    assert j(r)["result"] == "still_flagged" and j(r)["where"]["text"] == "sick" and len(shown.rc.calls) == 1
    before = shown.store.items[iid]["outcome"]
    r = client.post(f"{BASE}/items/{iid}/drill/finish", headers=auth_headers, json=_finish_body())
    assert r.status_code == 200 and j(r) == {"status": "success", "item_id": iid, "recorded": True}
    again = client.post(f"{BASE}/items/{iid}/drill/finish", headers=auth_headers, json=_finish_body())
    assert j(again)["recorded"] is True
    assert [e["kind"] for e in shown.store.events if e["kind"] == "drill_finished"] == ["drill_finished"]
    assert shown.store.items[iid]["outcome"] == before == "answer_shown"


def test_drill_finish_without_the_migration_is_a_200(client, auth_headers, shown):
    iid = _first(shown)
    _reveal(client, auth_headers, iid)
    shown.store.allowed_kinds.discard("drill_finished")
    r = client.post(f"{BASE}/items/{iid}/drill/finish", headers=auth_headers, json=_finish_body())
    assert r.status_code == 200 and j(r)["recorded"] is False
    assert not [e for e in shown.store.events if e["kind"] == "drill_finished"]


def test_drill_409_codes(client, auth_headers, shown):
    iid = _first(shown)
    for path, payload in (("check", {"surface": "repair_pass", "text": "It's a fine way."}),
                          ("finish", _finish_body())):
        r = client.post(f"{BASE}/items/{iid}/drill/{path}", headers=auth_headers, json=payload)
        assert r.status_code == 409 and j(r)["error_code"] == "NO_DRILL", path    # still open
    _reveal(client, auth_headers, iid)
    shown.store.lock_held.add(iid)
    r = client.post(f"{BASE}/items/{iid}/drill/check", headers=auth_headers,
                    json={"surface": "repair_pass", "text": "It's a fine way."})
    assert r.status_code == 409 and j(r)["error_code"] == "CHECK_IN_PROGRESS"
    shown.store.lock_held.clear()
    second = _items(shown)[1]["id"]
    client.post(f"{BASE}/items/{second}/dispute", headers=auth_headers, json={"surface": "repair_pass"})
    r = client.post(f"{BASE}/items/{second}/drill/check", headers=auth_headers,
                    json={"surface": "repair_pass", "text": "It's a fine way."})
    assert r.status_code == 409 and j(r)["error_code"] == "NO_DRILL"


def test_drill_400_401_403_404(client, auth_headers, shown):
    iid = _first(shown)
    _reveal(client, auth_headers, iid)
    for payload in ({"surface": "repair_pass", "text": ""}, {"surface": "repair_pass"},
                    {"surface": "nope", "text": "abc"}):
        r = client.post(f"{BASE}/items/{iid}/drill/check", headers=auth_headers, json=payload)
        assert r.status_code == 400 and j(r)["error_code"] == "BAD_REQUEST", payload
    r = client.post(f"{BASE}/items/{iid}/drill/check", headers=auth_headers,
                    json={"surface": "repair_pass", "text": "x" * 500})
    assert r.status_code == 400 and j(r)["error_code"] == "TEXT_TOO_LONG"
    for payload in (_finish_body(ended="nope"), _finish_body(client_check_id="nope"), {}):
        r = client.post(f"{BASE}/items/{iid}/drill/finish", headers=auth_headers, json=payload)
        assert r.status_code == 400, payload
    assert client.post(f"{BASE}/items/{iid}/drill/check", json={}).status_code == 401
    assert client.post(f"{BASE}/items/{iid}/drill/finish", json={}).status_code == 401
    shown.store.items[iid]["user_id"] = "someone-else"
    for path in ("check", "finish"):
        r = client.post(f"{BASE}/items/{iid}/drill/{path}", headers=auth_headers,
                        json=_finish_body() if path == "finish" else {"surface": "repair_pass", "text": "abc"})
        assert r.status_code == 403 and j(r)["error_code"] == "NOT_OWNER"
    for path in ("check", "finish"):
        r = client.post(f"{BASE}/items/999/drill/{path}", headers=auth_headers, json=_finish_body())
        assert r.status_code == 404 and j(r)["error_code"] == "NOT_FOUND"


def test_drill_routes_follow_the_flags(client, auth_headers, shown, monkeypatch):
    iid = _first(shown)
    _reveal(client, auth_headers, iid)
    monkeypatch.setattr(settings, "DT_REPAIR_DRILL", False)
    for path, payload in (("check", {"surface": "repair_pass", "text": "abc"}), ("finish", _finish_body())):
        r = client.post(f"{BASE}/items/{iid}/drill/{path}", headers=auth_headers, json=payload)
        assert r.status_code == 503 and j(r)["error_code"] == "DRILL_DISABLED", path
    assert j(_reveal(client, auth_headers, iid))["drill"] is None
    monkeypatch.setattr(settings, "DT_REPAIR_DRILL", True)
    monkeypatch.setattr(settings, "DT_GUIDED_REPAIR", False)
    for path in ("check", "finish"):
        r = client.post(f"{BASE}/items/{iid}/drill/{path}", headers=auth_headers, json={})
        assert r.status_code == 503 and j(r)["error_code"] == "REPAIR_DISABLED", path


def test_drill_endpoint_names_exist(app):
    for name in ("drill_check", "drill_finish"):
        assert f"dt_repair.{name}" in app.view_functions
