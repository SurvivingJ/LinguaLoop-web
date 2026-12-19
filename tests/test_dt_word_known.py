"""The "did you know this word?" answer for wrong-word mistakes
(services/dual_translation/word_known.py) and its route: the answer replaces the
grader's guess on the mistake, only the learner's own wrong-word mistakes can be
answered, the word gets vocabulary evidence when it is in the dictionary, and
nothing adds flashcards."""

import pytest

from services.dual_translation import word_known as wk
from tests.test_dt_profile_view import FakeDB, _Q

USER = "u1"


class _UQ(_Q):
    """The profile tests' query fake, plus update(...).eq(...).execute()."""

    def __init__(self, rows, log, name):
        super().__init__(rows, log)
        self.name, self.patch = name, None

    def update(self, patch):
        self.patch = patch
        return self

    def execute(self):
        if self.patch is not None:
            for r in self.rows:
                r.update(self.patch)
            self.log.append(("update", self.name, [r["id"] for r in self.rows], dict(self.patch)))
        return super().execute()


class DB(FakeDB):
    def table(self, name):
        self.log.append(("table", name))
        return _UQ(self.tables.setdefault(name, []), self.log, name)


def _err(id_, sub=10, subtype="word_choice", corrected="技法", variant="wrong_word"):
    return {"id": id_, "submission_id": sub, "subtype": subtype, "corrected_form": corrected,
            "explanation_variant": variant}


def _db(errors, user=USER):
    return DB({
        "dt_error_instance": errors,
        "dt_submission": [{"id": 10, "user_id": user, "passage_id": 5},
                          {"id": 11, "user_id": "someone-else", "passage_id": 5}],
        "dt_passage": [{"id": 5, "l2_language_id": 3}],
        "dim_vocabulary": [{"id": 900, "lemma": "技法", "language_id": 3}],
        "dim_word_senses": [{"id": 71, "vocab_id": 900, "sense_rank": 2, "definition_language_id": 3},
                            {"id": 70, "vocab_id": 900, "sense_rank": 1, "definition_language_id": 3},
                            {"id": 72, "vocab_id": 900, "sense_rank": 1, "definition_language_id": 2}],
        "user_vocabulary_knowledge": [],
    })


class Knowledge:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def update_from_word_tests_batch(self, **kw):
        self.calls.append(("word_test", kw))
        return [] if self.fail else [{"sense_id": r["sense_id"]} for r in kw["results"]]

    def update_from_self_report_batch(self, **kw):
        self.calls.append(("self_report", kw))
        return None if self.fail else [{"out_sense_id": s} for s in kw["sense_ids"]]


@pytest.fixture(autouse=True)
def _ja(monkeypatch):
    monkeypatch.setattr(wk, "_lang_code", lambda i: {3: "ja"}[i])


class TestAnswer:
    def test_new_to_me_marks_a_new_word_and_records_one_wrong_answer(self):
        db, k = _db([_err(1, variant="false_synonym")]), Knowledge()
        out = wk.answer(db, user_id=USER, error_ids=[1], answer="new", knowledge=k)
        assert out == {"group": "new", "updated": 1, "word_saved": True}
        assert db.tables["dt_error_instance"][0]["explanation_variant"] == "wrong_word"
        assert k.calls == [("word_test", {"user_id": USER, "language_id": 3,
                                          "results": [{"sense_id": 70, "is_correct": False}],
                                          "side_effects": False})]

    def test_knew_it_is_a_mix_up_and_the_self_report_known(self):
        db, k = _db([_err(1), _err(2, variant="wrong_sense")]), Knowledge()
        out = wk.answer(db, user_id=USER, error_ids=[1, 2], answer="mixed", knowledge=k)
        assert out["group"] == "mixed" and out["updated"] == 2
        variants = {e["id"]: e["explanation_variant"] for e in db.tables["dt_error_instance"]}
        assert variants == {1: "false_synonym", 2: "wrong_sense"}     # a wrong_sense guess is a mix-up too
        assert [u for u in db.log if u[0] == "update"] == [("update", "dt_error_instance", [1],
                                                            {"explanation_variant": "false_synonym"})]
        assert k.calls == [("self_report", {"user_id": USER, "language_id": 3, "sense_ids": [70]})]

    def test_senses_the_learner_already_has_are_preferred(self):
        db, k = _db([_err(1)]), Knowledge()
        db.tables["user_vocabulary_knowledge"] = [{"user_id": USER, "sense_id": 71}]
        wk.answer(db, user_id=USER, error_ids=[1], answer="new", knowledge=k)
        assert k.calls[0][1]["results"] == [{"sense_id": 71, "is_correct": False}]

    def test_a_word_not_in_the_dictionary_still_saves_the_answer(self):
        db, k = _db([_err(1, corrected="とても長い言い回し")]), Knowledge()
        out = wk.answer(db, user_id=USER, error_ids=[1], answer="mixed", knowledge=k)
        assert out["word_saved"] is None and k.calls == []
        assert db.tables["dt_error_instance"][0]["explanation_variant"] == "false_synonym"

    def test_a_failed_vocabulary_write_keeps_the_answer(self):
        db = _db([_err(1, variant="false_synonym")])
        out = wk.answer(db, user_id=USER, error_ids=[1], answer="new", knowledge=Knowledge(fail=True))
        assert out["word_saved"] is False
        assert db.tables["dt_error_instance"][0]["explanation_variant"] == "wrong_word"

    @pytest.mark.parametrize("errors, ids", [
        ([_err(1, sub=11)], [1]),                         # someone else's mistake
        ([_err(1, subtype="tam", variant=None)], [1]),    # not a wrong-word mistake
        ([_err(1)], [1, 2]),                              # one of them does not exist
    ])
    def test_only_the_learners_own_wrong_word_mistakes(self, errors, ids):
        db, k = _db(errors), Knowledge()
        with pytest.raises(wk.WordKnownError) as e:
            wk.answer(db, user_id=USER, error_ids=ids, answer="new", knowledge=k)
        assert e.value.status == 404
        assert not [u for u in db.log if u[0] == "update"] and k.calls == []

    @pytest.mark.parametrize("ids, answer", [([1], "maybe"), ([], "new"), (["x"], "new"),
                                             (list(range(1, 30)), "new"), (None, "new")])
    def test_bad_requests(self, ids, answer):
        with pytest.raises(wk.WordKnownError) as e:
            wk.answer(_db([_err(1)]), user_id=USER, error_ids=ids, answer=answer, knowledge=Knowledge())
        assert e.value.status == 400

    def test_group_of(self):
        assert wk.group_of("wrong_word") == "new" and wk.group_of(None) == "new"
        assert wk.group_of("false_synonym") == "mixed" and wk.group_of("wrong_sense") == "mixed"


class TestRoute:
    def test_saves_and_returns_the_group(self, client, app, auth_headers, monkeypatch):
        from routes import dual_translation as dt_routes
        seen = {}
        app.supabase_service = object()
        monkeypatch.setattr(dt_routes.word_known, "answer",
                            lambda db, **kw: seen.update(kw) or {"group": "new", "updated": 1, "word_saved": None})
        r = client.post("/api/dual-translation/word-known", json={"error_ids": [4], "answer": "new"},
                        headers=auth_headers)
        assert r.status_code == 200
        assert seen == {"user_id": "test-user-id-123", "error_ids": [4], "answer": "new"}

    @pytest.mark.parametrize("status", [400, 404])
    def test_errors(self, client, app, auth_headers, monkeypatch, status):
        from routes import dual_translation as dt_routes
        app.supabase_service = object()

        def boom(db, **kw):
            raise wk.WordKnownError(status, "X", "nope")
        monkeypatch.setattr(dt_routes.word_known, "answer", boom)
        r = client.post("/api/dual-translation/word-known", json={}, headers=auth_headers)
        assert r.status_code == status

    def test_requires_auth(self, client):
        assert client.post("/api/dual-translation/word-known", json={}).status_code == 401
