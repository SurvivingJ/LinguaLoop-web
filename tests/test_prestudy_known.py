"""Prestudy "I already know this word" (ADR-078): the self-report write, its route,
and what it changes in the evidence route and the session record. Everything is mocked.
"""

import json
from types import SimpleNamespace

import pytest

import routes.tests.prestudy as test_routes
from services import prestudy
from services.vocabulary.knowledge_service import VocabularyKnowledgeService

T1 = '11111111-1111-1111-1111-111111111111'
TEST_ROW = {'id': T1, 'slug': 'cats', 'language_id': 3, 'vocab_sense_ids': [11, 12]}


def resp_json(resp):
    return json.loads(resp.data)


class _Rpc:
    """db.rpc(...).execute(): returns rows, or raises."""

    def __init__(self, rows=None, error=None):
        self.rows, self.error, self.calls = rows, error, []

    def __call__(self, name, params):
        self.calls.append((name, params))

        def execute():
            if self.error:
                raise RuntimeError(self.error)
            return SimpleNamespace(data=self.rows)
        return SimpleNamespace(execute=execute)


class _Db:
    def __init__(self, rpc):
        self.rpc = rpc


def _rows(*ids):
    return [{'out_sense_id': i, 'out_p_known_before': 0.2, 'out_p_known_after': 0.9, 'out_status': 'known'}
            for i in ids]


# ---------------------------------------------------------------------------
# The knowledge service: an evidence kind of its own, with no side effects
# ---------------------------------------------------------------------------

class TestKnowledgeServiceSelfReport:

    def test_calls_the_self_report_rpc_with_deduplicated_ids(self):
        rpc = _Rpc(_rows(11, 12))
        out = VocabularyKnowledgeService(_Db(rpc)).update_from_self_report_batch('u', 3, [11, 12, 11])
        assert rpc.calls == [('update_vocabulary_from_self_report_batch',
                              {'p_user_id': 'u', 'p_language_id': 3, 'p_sense_ids': [11, 12]})]
        assert [r['out_sense_id'] for r in out] == [11, 12]

    def test_runs_no_side_effects(self, monkeypatch):
        svc = VocabularyKnowledgeService(_Db(_Rpc(_rows(11))))

        def boom(*a, **k):
            raise AssertionError('a self-report must not run side effects')
        for name in ('apply_side_effects', 'create_flashcards', 'seed_ladder', '_trigger_frequency_inference'):
            monkeypatch.setattr(svc, name, boom)
        assert svc.update_from_self_report_batch('u', 3, [11])

    def test_nothing_to_write_is_an_empty_list_not_a_failure(self):
        rpc = _Rpc(_rows())
        assert VocabularyKnowledgeService(_Db(rpc)).update_from_self_report_batch('u', 3, []) == []
        assert rpc.calls == []

    def test_a_failed_write_is_none(self):
        assert VocabularyKnowledgeService(_Db(_Rpc(error='function does not exist'))) \
            .update_from_self_report_batch('u', 3, [11]) is None


# ---------------------------------------------------------------------------
# services.prestudy.record_self_reported_known
# ---------------------------------------------------------------------------

class TestRecordSelfReportedKnown:

    def test_only_the_tests_senses_are_written(self):
        rpc = _Rpc(_rows(11))
        out = prestudy.record_self_reported_known(_Db(rpc), 'u', 3, [11, '999', 'x', None], {11, 12})
        assert out == [11]
        assert rpc.calls[0][1]['p_sense_ids'] == [11]

    def test_no_sense_of_the_test_writes_nothing(self):
        rpc = _Rpc(_rows())
        assert prestudy.record_self_reported_known(_Db(rpc), 'u', 3, [999], {11}) == []
        assert rpc.calls == []

    def test_a_failed_write_is_none(self):
        assert prestudy.record_self_reported_known(_Db(_Rpc(error='x')), 'u', 3, [11], {11}) is None


# ---------------------------------------------------------------------------
# POST /api/tests/<id>/prestudy/known
# ---------------------------------------------------------------------------

class TestKnownRoute:

    @pytest.fixture(autouse=True)
    def _test_row(self, monkeypatch):
        monkeypatch.setattr(test_routes, '_find_test_for_prestudy', lambda db, i, **_kw: TEST_ROW)
        monkeypatch.setattr(prestudy, 'test_sense_ids', lambda db, t: {11, 12})

    def test_saves_and_returns_the_written_ids(self, client, auth_headers, monkeypatch):
        seen = {}
        monkeypatch.setattr(prestudy, 'record_self_reported_known',
                            lambda db, u, lang, ids, allowed: seen.update(ids=ids, lang=lang, allowed=allowed) or [11])
        resp = client.post('/api/tests/cats/prestudy/known', headers=auth_headers, json={'sense_ids': [11, 999]})
        assert resp.status_code == 200
        body = resp_json(resp)
        assert body['saved'] is True and body['sense_ids'] == [11]
        assert seen['lang'] == 3 and seen['allowed'] == {11, 12}

    def test_a_failed_write_reports_not_saved(self, client, auth_headers, monkeypatch):
        monkeypatch.setattr(prestudy, 'record_self_reported_known', lambda *a, **k: None)
        resp = client.post('/api/tests/cats/prestudy/known', headers=auth_headers, json={'sense_ids': [11]})
        body = resp_json(resp)
        assert resp.status_code == 200 and body['saved'] is False and body['sense_ids'] == []

    @pytest.mark.parametrize('body', [{}, {'sense_ids': []}, {'sense_ids': 'x'}, {'sense_ids': list(range(201))}])
    def test_rejects_a_missing_empty_or_oversized_list(self, client, auth_headers, body):
        resp = client.post('/api/tests/cats/prestudy/known', headers=auth_headers, json=body)
        assert resp.status_code == 400

    def test_unknown_test_is_404(self, client, auth_headers, monkeypatch):
        monkeypatch.setattr(test_routes, '_find_test_for_prestudy', lambda db, i, **_kw: None)
        resp = client.post('/api/tests/nope/prestudy/known', headers=auth_headers, json={'sense_ids': [11]})
        assert resp.status_code == 404

    def test_requires_login(self, client):
        assert client.post('/api/tests/cats/prestudy/known', json={'sense_ids': [11]}).status_code in (401, 403)


# ---------------------------------------------------------------------------
# The evidence route: a marked word is the learner's last word on that word
# ---------------------------------------------------------------------------

class TestEvidenceSkipsMarkedWords:

    def test_marked_words_get_no_evidence_exercises_followup_generation_or_intro_admission(
            self, client, auth_headers, monkeypatch):
        monkeypatch.setattr(test_routes, '_find_test_for_prestudy', lambda db, i, **_kw: TEST_ROW)
        monkeypatch.setattr(prestudy, 'test_sense_ids', lambda db, t: {11, 12})
        monkeypatch.setattr(prestudy, 'get_session', lambda db, u, sid: {
            'id': sid, 'test_id': T1, 'status': 'open', 'mode': 'prime', 'language_id': 3})
        seen = {}
        monkeypatch.setattr(prestudy, 'complete_session',
                            lambda db, u, s, m, allowed, reasons: seen.update(reasons=reasons, metrics=m) or {'session_id': s['id']})
        monkeypatch.setattr(prestudy, 'senses_with_exercises', lambda db, ids: set())
        monkeypatch.setattr(prestudy, 'request_generation',
                            lambda db, ids, lang, have: seen.update(generation=ids) or 1)
        monkeypatch.setattr(test_routes, '_record_prestudy_exercises',
                            lambda db, u, ex, allowed: seen.update(ex_allowed=allowed) or 0)

        class _Svc:
            def __init__(self, db=None):
                pass

            def update_from_word_tests_batch(self, **kw):
                seen['evidence'] = kw['results']
                return []
        monkeypatch.setattr(test_routes, 'VocabularyKnowledgeService', _Svc)
        monkeypatch.setattr('services.intro_drill.admit_prestudy',
                            lambda svc, u, lang, drilled, met: seen.update(drilled=drilled) or {})
        monkeypatch.setattr('services.practice_session_service.PracticeSessionService', lambda db: object())

        # 11 was answered "I don't know" twice and then marked known; 12 is an ordinary word
        body = {'session_id': 'ps1',
                'answers': [{'sense_id': 11, 'idk': True}, {'sense_id': 11, 'idk': True},
                            {'sense_id': 12, 'correct': True}],
                'exercise_answers': [{'exercise_id': 'e1', 'correct': True}],
                'metrics': {'words_quizzed': [11, 12], 'marked_known_sense_ids': [11]}}
        resp = client.post('/api/tests/cats/prestudy/evidence', headers=auth_headers, json=body)
        assert resp.status_code == 200
        assert seen['evidence'] == [{'sense_id': 12, 'is_correct': True}]
        assert seen['ex_allowed'] == {12}
        assert seen['reasons'] == {}          # 11's two "I don't know"s do not schedule a next-day review
        assert seen['generation'] == [12]
        assert seen['drilled'] == [12]
        assert seen['metrics']['marked_known_sense_ids'] == [11]


# ---------------------------------------------------------------------------
# The session record keeps who marked what, and survives a missing column
# ---------------------------------------------------------------------------

class _SessionDb:
    """prestudy_sessions updates only; the first update fails when it carries
    ``marked_known_senses`` and ``column_missing`` is set (migration not applied)."""

    def __init__(self, column_missing=False):
        self.column_missing = column_missing
        self.updates = []

    def table(self, name):
        db = self

        class _Q:
            def update(self, payload):
                self.payload = payload
                return self

            def __getattr__(self, n):
                return lambda *a, **k: self

            def execute(self):
                if name == 'prestudy_sessions':
                    if db.column_missing and 'marked_known_senses' in self.payload:
                        raise RuntimeError("column prestudy_sessions.marked_known_senses does not exist")
                    db.updates.append(self.payload)
                return SimpleNamespace(data=[])
        return _Q()


class TestSessionRecord:
    SESSION = {'id': 'ps1', 'status': 'open', 'mode': 'prime', 'language_id': 3}

    def test_marked_known_senses_are_stored_restricted_to_the_test(self):
        db = _SessionDb()
        prestudy.complete_session(db, 'u', self.SESSION,
                                  {'marked_known_sense_ids': [11, 999, 'x']}, {11, 12}, {})
        assert db.updates[0]['marked_known_senses'] == [11]

    def test_no_marks_leaves_the_column_out(self):
        db = _SessionDb()
        prestudy.complete_session(db, 'u', self.SESSION, {}, {11, 12}, {})
        assert 'marked_known_senses' not in db.updates[0]

    def test_without_the_migration_the_rest_of_the_record_is_still_written(self):
        db = _SessionDb(column_missing=True)
        prestudy.complete_session(db, 'u', self.SESSION,
                                  {'marked_known_sense_ids': [11], 'exposures': 7}, {11, 12}, {})
        assert len(db.updates) == 1
        assert 'marked_known_senses' not in db.updates[0] and db.updates[0]['exposures'] == 7
