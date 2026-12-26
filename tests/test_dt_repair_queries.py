"""The practice queue reads the database once per table, not once per item."""

from datetime import timedelta

import pytest

from services.dual_translation.repair import sentences, service, settings
from tests._dt_repair_fakes import CountingDB
from tests.test_dt_repair_service import NOW, USER

SENTENCES = ["It's a sick way to learn.", "You can make things without it."]
GOLD = ["It's a great way to learn.", "You can make things with it."]


def _db(n):
    """n due items, each from a different submission, passage and test."""
    text, gold = " ".join(SENTENCES), " ".join(GOLD)
    tables = {k: [] for k in ("dt_submission", "dt_passage", "dt_error_instance", "dt_repair_item",
                              "dt_repair_session", "test_sentences", "test_sentence_references")}
    for i in range(1, n + 1):
        test = f"test-{i}"
        tables["dt_submission"].append({
            "id": i, "user_id": USER, "passage_id": 100 + i, "l1_language_id": 1, "reproduction": text,
            "created_at": NOW.isoformat()})
        tables["dt_passage"].append({
            "id": 100 + i, "l2_text": gold, "l2_language_id": 2, "age_tier": 4, "status": "active",
            "source_ref_id": test, "sentence_start": i, "sentence_end": i + 1})
        for k in range(20):  # a longer test than the window: the rest must not leak in
            sid = 1000 * i + k
            tables["test_sentences"].append({"id": sid, "test_id": test, "idx": k})
            tables["test_sentence_references"].append({
                "sentence_id": sid, "l1_language_id": 1, "l1_text": f"测试{i}句{k}。", "is_active": True,
                "review_verdict": "pass"})
        tables["dt_error_instance"].append({
            "id": i, "submission_id": i, "sentence_index": 0, "span_reproduction": [7, 11],
            "span_reference": [7, 12], "subtype": "register", "severity": "major", "confidence": 0.9,
            "span_source": "exact", "correction_source": "model_quote", "learner_form": "sick",
            "corrected_form": "great", "explanation": "", "model_note": None, "explanation_source": "template"})
        tables["dt_repair_item"].append({
            "id": i, "user_id": USER, "submission_id": i, "error_id": i, "l2_language_id": 2,
            "sentence_index": 0, "step_kind": "repair", "ladder": "full", "location_available": True,
            "subtype": "register", "severity": "major", "repro_start": 0, "repro_end": len(SENTENCES[0]),
            "ref_start": 0, "ref_end": len(GOLD[0]), "queue_status": "due",
            # not due yet: `ahead` pulls every one of them forward, the write that used to be one per item
            "due_on": (NOW + timedelta(days=2)).date().isoformat(), "not_before": None,
            "expires_at": (NOW + timedelta(days=20)).isoformat(), "sitting": 0, "active": {}})
    return CountingDB(**tables)


@pytest.fixture(autouse=True)
def boundaries(monkeypatch):
    monkeypatch.setattr(service, "_now", lambda: NOW)
    monkeypatch.setattr(service, "_local_today", lambda db, u, l2: NOW.date())
    monkeypatch.setattr(service, "_local_date_of", lambda db, u, l2, inst: str(inst)[:10])
    monkeypatch.setattr(service, "_lang_code", {1: "zh", 2: "en"}.get)
    monkeypatch.setattr(settings, "DT_REPAIR_DAILY_ITEMS", 12)


def test_the_number_of_queries_does_not_grow_with_the_number_of_items():
    counts = {}
    for n in (1, 3, 6, 12):
        db = _db(n)
        items = service.practice_due(db, USER, 2, ahead=True)["items"]
        assert len(items) == n
        for step in items:
            i = step["item_id"]
            assert step["prompt_l1"] == f"测试{i}句{i}。" and step["flow"] == "retranslate"
            assert step["learner_marks"] == [[7, 11]] and step["reasons"] and step["where"]["text"] == "sick"
        assert all(r["due_on"] == NOW.date().isoformat() for r in db.tables["dt_repair_item"])
        counts[n] = len(db.queries)
    # 2 session reads, expire, due items, pull forward; then one each for submissions, passages,
    # errors, sentences and references
    assert set(counts.values()) == {10}


def test_an_empty_queue_reads_nothing_more():
    db = _db(0)
    assert service.practice_due(db, USER, 2) == {"total_due": 0, "items": []}
    assert len(db.queries) == 4


def test_the_passage_as_the_learner_was_shown_it():
    """What the grader gets as SRC (ADR-091): the sentences of the window, and only those."""
    db = _db(2)
    assert sentences.shown_passage_text(db, db.tables["dt_passage"][1], 1, "zh") == "测试2句2。测试2句3。"
    db.tables["test_sentence_references"].clear()
    assert sentences.shown_passage_text(db, db.tables["dt_passage"][1], 1, "zh") is None
