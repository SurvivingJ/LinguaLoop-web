"""Claim-before-grade across workers (dt_submission grading claim).

A duplicate submit on another worker used to pay the grader twice: the
only pre-grade guard was a lock inside one process. Now a submit atomically
claims the submission row (conditional update on
grading_claimed_at/grading_claim_token, migrations/dt_grading_claim.sql);
the loser waits for the stored grade — or for the claim to clear — like a
same-process duplicate, and a stale claim (dead worker) is taken over
after the lease.

The fake DB below implements the conditional-update semantics the claim
relies on (eq / is null / lt filters applied atomically under a lock,
updated rows returned), as PostgREST does.
"""

import json
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

import routes.dual_translation as dt_routes
from config import Config

OWNER = 'test-user-id-123'  # conftest's mocked auth identity
SID = 5


class FakeQuery:
    def __init__(self, store, name):
        self.store, self.name = store, name
        self.op, self.payload, self.columns, self.filters = 'select', None, None, []
        self._limit = None

    def select(self, columns='*', **_):
        self.columns = None if columns.strip() == '*' else [c.strip() for c in columns.split(',')]
        return self

    def eq(self, col, val):
        self.filters.append(lambda r: r.get(col) == val)
        return self

    def is_(self, col, val):
        assert val == 'null'
        self.filters.append(lambda r: r.get(col) is None)
        return self

    def lt(self, col, val):
        self.filters.append(lambda r: r.get(col) is not None and str(r.get(col)) < str(val))
        return self

    def limit(self, n):
        self._limit = n
        return self

    def update(self, payload):
        self.op, self.payload = 'update', payload
        return self

    def execute(self):
        with self.store.lock:
            if self.store.missing_claim_columns and (
                    (self.op == 'update' and any(k.startswith('grading_claim')
                                                 for k in self.payload))
                    or (self.columns and any(c.startswith('grading_claim')
                                             for c in self.columns))):
                err = Exception("Could not find the 'grading_claimed_at' column "
                                "of 'dt_submission' in the schema cache")
                err.code = 'PGRST204'
                raise err
            rows = self.store.tables.setdefault(self.name, [])
            hit = [r for r in rows if all(f(r) for f in self.filters)]
            if self.op == 'update':
                for r in hit:
                    r.update(self.payload)
                return type('R', (), {'data': [dict(r) for r in hit]})()
            if self._limit is not None:
                hit = hit[:self._limit]
            if self.columns is None:
                data = [dict(r) for r in hit]
            else:
                data = [{c: r.get(c) for c in self.columns} for r in hit]
            return type('R', (), {'data': data})()


class FakeStore:
    def __init__(self, submission=None):
        row = {'id': SID, 'user_id': OWNER, 'passage_id': 9, 'l1_language_id': 2,
               'reproduction': '', 'grading_claimed_at': None, 'grading_claim_token': None}
        row.update(submission or {})
        self.tables = {'dt_submission': [row]}
        self.lock = threading.Lock()
        self.missing_claim_columns = False

    def table(self, name):
        return FakeQuery(self, name)

    @property
    def submission(self):
        return self.tables['dt_submission'][0]


@pytest.fixture(autouse=True)
def _reset_claim_state(monkeypatch):
    dt_routes._claim_columns_state.update(unavailable_until=0.0, logged=False)
    monkeypatch.setattr(dt_routes, '_CLAIM_POLL_S', 0.01)
    yield
    dt_routes._claim_columns_state.update(unavailable_until=0.0, logged=False)


def _iso_ago(seconds):
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat()


class TestTryClaim:

    def test_winner_claims_loser_is_held(self):
        store = FakeStore()
        assert dt_routes._try_claim(store, SID, 'token-a') == 'claimed'
        assert store.submission['grading_claim_token'] == 'token-a'
        assert dt_routes._try_claim(store, SID, 'token-b') == 'held'
        assert store.submission['grading_claim_token'] == 'token-a'

    def test_only_the_holder_releases(self):
        store = FakeStore()
        assert dt_routes._try_claim(store, SID, 'token-a') == 'claimed'
        dt_routes._release_claim(store, SID, 'token-b')
        assert store.submission['grading_claim_token'] == 'token-a'
        dt_routes._release_claim(store, SID, 'token-a')
        assert store.submission['grading_claim_token'] is None
        assert store.submission['grading_claimed_at'] is None
        assert dt_routes._try_claim(store, SID, 'token-b') == 'claimed'

    def test_stale_claim_is_taken_over_fresh_claim_is_not(self):
        fresh = FakeStore({'grading_claimed_at': _iso_ago(60),
                           'grading_claim_token': 'dead-worker'})
        assert dt_routes._try_claim(fresh, SID, 'token-a') == 'held'

        stale = FakeStore({'grading_claimed_at': _iso_ago(dt_routes._CLAIM_LEASE_S + 60),
                           'grading_claim_token': 'dead-worker'})
        assert dt_routes._try_claim(stale, SID, 'token-a') == 'claimed'
        assert stale.submission['grading_claim_token'] == 'token-a'
        # The dead worker's late release cannot clear the new claim.
        dt_routes._release_claim(stale, SID, 'dead-worker')
        assert stale.submission['grading_claim_token'] == 'token-a'

    def test_missing_columns_degrade_and_pause_claims(self):
        store = FakeStore()
        store.missing_claim_columns = True
        assert dt_routes._try_claim(store, SID, 'token-a') == 'unavailable'
        assert dt_routes._claim_columns_state['logged'] is True
        # Paused: no further claim statement is attempted until the probe.
        store.missing_claim_columns = False
        assert dt_routes._try_claim(store, SID, 'token-a') == 'unavailable'
        dt_routes._claim_columns_state['unavailable_until'] = 0.0
        assert dt_routes._try_claim(store, SID, 'token-a') == 'claimed'

    def test_disabled_by_config(self, monkeypatch):
        monkeypatch.setattr(Config, 'DT_GRADING_CLAIM', False)
        assert dt_routes._try_claim(FakeStore(), SID, 'token-a') == 'unavailable'


class TestSubmitClaim:
    """The submit route on the claim fake; grading/persistence stubbed."""

    @pytest.fixture
    def wired(self, app, monkeypatch):
        store = FakeStore()
        app.supabase_service = store
        state = {'store': store, 'grade_calls': 0, 'cached': [None]}
        monkeypatch.setattr(dt_routes, '_get_submission', lambda db, sid: {
            'id': SID, 'user_id': OWNER, 'passage_id': 9, 'l1_language_id': 2})
        monkeypatch.setattr(dt_routes, '_cached_grade',
                            lambda db, sid: state['cached'].pop(0) if len(state['cached']) > 1
                            else state['cached'][0])
        monkeypatch.setattr(dt_routes, '_get_passage', lambda db, pid: {
            'id': 9, 'l2_text': 'gold', 'l2_language_id': 3, 'age_tier': 3, 'status': 'active'})
        monkeypatch.setattr(dt_routes, '_tokens_used_today', lambda db, uid: 0)
        monkeypatch.setattr(dt_routes, '_persist_grade', lambda *a, **k: True)
        monkeypatch.setattr(dt_routes, '_persist_grading_assets', lambda *a, **k: None)
        monkeypatch.setattr(dt_routes, 'credit_study_time', lambda *a, **k: None)
        monkeypatch.setattr(dt_routes.repair_hooks, 'after_grade',
                            lambda db, contract, **kw: {**contract, 'answered_by': 'fresh'})
        monkeypatch.setattr(dt_routes.repair_hooks, 'for_cached',
                            lambda db, uid, sid, c: {**c, 'answered_by': 'cached'})

        def _grade(db, **kwargs):
            state['grade_calls'] += 1
            # The claim is held while grading.
            assert store.submission['grading_claim_token']
            return {'scores': {'accuracy': 3}, 'overall_band': 3, 'diff': [], 'errors': [],
                    'grader_trace': {'tokens': {'in': 0, 'out': 0}}}
        monkeypatch.setattr(dt_routes, 'grade_submission', _grade)
        return state

    def _post(self, client, headers):
        return client.post(f'/api/dual-translation/{SID}/submit', headers=headers,
                           json={'reproduction': 'my attempt'})

    def test_winner_grades_once_and_releases_the_claim(self, client, auth_headers, wired):
        resp = self._post(client, auth_headers)
        assert resp.status_code == 200, resp.data
        assert json.loads(resp.data)['answered_by'] == 'fresh'
        assert wired['grade_calls'] == 1
        assert wired['store'].submission['grading_claim_token'] is None
        assert wired['store'].submission['grading_claimed_at'] is None

    def test_loser_waits_and_serves_the_stored_grade(self, client, auth_headers, wired, monkeypatch):
        store = wired['store']
        store.submission.update(grading_claimed_at=_iso_ago(5),
                                grading_claim_token='other-worker')
        monkeypatch.setattr(dt_routes, '_SUBMIT_LOCK_WAIT_S', 5)
        stored = {'scores': {'accuracy': 2}, 'overall_band': 2, 'diff': [], 'errors': [],
                  'grader_trace': {'tokens': {'in': 0, 'out': 0}}, 'provisional': False}
        # Initial cache check misses; the holder's grade lands while waiting.
        wired['cached'] = [None, stored]
        resp = self._post(client, auth_headers)
        assert resp.status_code == 200, resp.data
        body = json.loads(resp.data)
        assert body['overall_band'] == 2 and body['answered_by'] == 'cached'
        assert wired['grade_calls'] == 0  # the grader was not paid twice
        # The other worker's claim is untouched.
        assert store.submission['grading_claim_token'] == 'other-worker'

    def test_loser_grades_after_the_holder_releases_without_a_grade(
            self, client, auth_headers, wired, monkeypatch):
        store = wired['store']
        store.submission.update(grading_claimed_at=_iso_ago(5),
                                grading_claim_token='other-worker')
        monkeypatch.setattr(dt_routes, '_SUBMIT_LOCK_WAIT_S', 5)

        def _release_soon():
            time.sleep(0.1)
            with store.lock:
                store.submission.update(grading_claimed_at=None, grading_claim_token=None)
        threading.Thread(target=_release_soon).start()
        resp = self._post(client, auth_headers)
        assert resp.status_code == 200, resp.data
        assert json.loads(resp.data)['answered_by'] == 'fresh'
        assert wired['grade_calls'] == 1
        assert store.submission['grading_claim_token'] is None

    def test_stale_claim_from_a_dead_worker_does_not_stick_the_submission(
            self, client, auth_headers, wired):
        wired['store'].submission.update(
            grading_claimed_at=_iso_ago(dt_routes._CLAIM_LEASE_S + 60),
            grading_claim_token='dead-worker')
        resp = self._post(client, auth_headers)
        assert resp.status_code == 200, resp.data
        assert wired['grade_calls'] == 1
        assert wired['store'].submission['grading_claim_token'] is None

    def test_missing_claim_columns_grade_as_before(self, client, auth_headers, wired, monkeypatch):
        wired['store'].missing_claim_columns = True
        # Without a claim there is no token to assert on while grading.
        monkeypatch.setattr(dt_routes, 'grade_submission', lambda db, **kw: {
            'scores': {'accuracy': 3}, 'overall_band': 3, 'diff': [], 'errors': [],
            'grader_trace': {'tokens': {'in': 0, 'out': 0}}})
        resp = self._post(client, auth_headers)
        assert resp.status_code == 200, resp.data
        assert json.loads(resp.data)['overall_band'] == 3
