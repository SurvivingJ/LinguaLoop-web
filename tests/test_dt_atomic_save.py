"""ADR-061 / TASK-1206: the Python side of the transactional Dual Translation save.

The SQL (one transaction, one per-submission lock) is tested in
``tests/test_dt_transactional_save_sql.py`` against a real Postgres. Here: the client
(``atomic_save``), ``_persist_grade`` and the submit route, and ``repair.service.start_session``,
with a fake database that answers the two RPCs the way the SQL does.

Until ``migrations/dt_transactional_save.sql`` is applied the functions do not exist, and every
path must then behave exactly as before (the older tests cover that path; the "not deployed"
cases here pin the fall-back itself).
"""

import copy
import json

import pytest

import routes.dual_translation as dt_routes
from services.dual_translation import atomic_save
from services.dual_translation.repair import hooks as repair_hooks
from tests.test_dt_repair_service import REPRO, USER, contract_for, error_rows, scenario  # noqa: F401
from tests.test_dt_submit_concurrency import (
    SID, FakeStore, _contract, _forms, _store, _winner_persists,
)


@pytest.fixture(autouse=True)
def _rpc_on(monkeypatch):
    """conftest pins the save off; these tests are about it being on."""
    monkeypatch.setenv('DT_TRANSACTIONAL_SAVE', 'auto')
    atomic_save.reset()


class NotDeployed(Exception):
    def __init__(self, name):
        super().__init__(f"{{'code': 'PGRST202', 'message': 'Could not find the function public.{name}'}}")


class _Call:
    def __init__(self, fn):
        self.fn = fn

    def execute(self):
        return type('R', (), {'data': self.fn()})()


class RpcStore(FakeStore):
    """The submit-concurrency FakeStore plus dt_save_graded_submission, with the SQL's behaviour."""

    def __init__(self, tables, deployed=True):
        super().__init__(tables)
        self.deployed = deployed
        self.rpc_calls = []
        self.fail_with = None

    def rpc(self, name, params):
        self.rpc_calls.append((name, copy.deepcopy(params)))

        def run():
            if not self.deployed:
                raise NotDeployed(name)
            if self.fail_with is not None:
                raise self.fail_with
            assert name == 'dt_save_graded_submission', name
            sid = params['p_submission_id']
            if any(g['submission_id'] == sid for g in self.rows('dt_grade')):
                return {'saved': False}
            for sub in self.rows('dt_submission'):
                if sub['id'] == sid:
                    sub['reproduction'] = params['p_reproduction']
                    sub['idempotency_key'] = params['p_idempotency_key']
            ids = []
            for row in params['p_errors']:
                new = {**row, 'submission_id': sid, 'id': self.new_id()}
                self.rows('dt_error_instance').append(new)
                ids.append(new['id'])
            self.rows('dt_grade').append({
                'id': self.new_id(), 'submission_id': sid, 'scores': params['p_scores'],
                'overall_band': params['p_overall_band'], 'diff': params['p_diff'],
                'grader_trace': params['p_grader_trace']})
            return {'saved': True, 'error_ids': ids}
        return _Call(run)


def _rpc_store(**kw):
    base = _store()
    return RpcStore(base.tables, **kw)


def _no_table_writes(store):
    def boom(query):
        assert query.op == 'select', f'{query.op} on {query.name}: the RPC should have done this'
    store.on_execute = boom


# ---------------------------------------------------------------------------
# The client
# ---------------------------------------------------------------------------

class TestClient:
    def test_a_result_is_returned_and_a_one_row_list_is_unwrapped(self):
        class DB:
            def rpc(self, name, params):
                return _Call(lambda: [{'saved': True}])
        assert atomic_save.call(DB(), 'dt_save_graded_submission', {}) == (True, {'saved': True})

    def test_a_missing_function_means_not_deployed_and_is_remembered(self, monkeypatch):
        db = RpcStore({}, deployed=False)
        assert atomic_save.call(db, 'dt_save_graded_submission', {}) == (False, None)
        assert atomic_save.call(db, 'dt_save_graded_submission', {}) == (False, None)
        assert len(db.rpc_calls) == 1  # not asked again within the recheck window

        later = atomic_save.time.monotonic() + atomic_save.MISSING_RECHECK_S + 1
        monkeypatch.setattr(atomic_save.time, 'monotonic', lambda: later)
        db.deployed = True
        db.rpc = lambda name, params: _Call(lambda: {'saved': True})  # it has been deployed since
        assert atomic_save.call(db, 'dt_save_graded_submission', {}) == (True, {'saved': True})

    def test_the_memory_is_per_function(self):
        db = RpcStore({}, deployed=False)
        atomic_save.call(db, 'dt_save_graded_submission', {})
        atomic_save.call(db, 'dt_save_repair_session', {})
        assert [name for name, _ in db.rpc_calls] == ['dt_save_graded_submission', 'dt_save_repair_session']

    @pytest.mark.parametrize('error', [RuntimeError('connection reset'), TimeoutError('read timed out'),
                                       RuntimeError('permission denied for function dt_save_graded_submission')])
    def test_any_other_error_is_raised_and_not_remembered(self, error):
        db = RpcStore({})
        db.fail_with = error
        with pytest.raises(type(error)):
            atomic_save.call(db, 'dt_save_graded_submission', {})
        db.fail_with = None
        db.deployed = False
        assert atomic_save.call(db, 'dt_save_graded_submission', {}) == (False, None)
        assert len(db.rpc_calls) == 2  # the first failure did not mark it missing

    def test_switched_off_never_calls_the_database(self, monkeypatch):
        monkeypatch.setenv('DT_TRANSACTIONAL_SAVE', 'off')
        db = RpcStore({})
        assert atomic_save.enabled() is False
        assert atomic_save.call(db, 'dt_save_graded_submission', {}) == (False, None)
        assert db.rpc_calls == []

    def test_a_client_without_rpc_means_not_deployed(self):
        assert atomic_save.call(object(), 'dt_save_graded_submission', {}) == (False, None)
        assert atomic_save.call(None, 'dt_save_graded_submission', {}) == (False, None)

    @pytest.mark.parametrize('data', [None, [], [{'a': 1}, {'b': 2}], 'ok', 3])
    def test_a_result_that_is_not_one_object_is_an_error(self, data):
        class DB:
            def rpc(self, name, params):
                return _Call(lambda: data)
        with pytest.raises(RuntimeError, match='unusable result'):
            atomic_save.call(DB(), 'dt_save_graded_submission', {})

    def test_save_graded_submission_passes_the_named_arguments(self):
        db = _rpc_store()
        out = atomic_save.save_graded_submission(
            db, submission_id=SID, reproduction='mine', idempotency_key='k1',
            error_rows=[{'learner_form': 'x'}], scores={'accuracy': 3}, overall_band=3,
            diff=[], grader_trace={'tier': 'tier2'})
        assert out is True
        (name, params), = db.rpc_calls
        assert name == 'dt_save_graded_submission'
        assert params == {'p_submission_id': SID, 'p_reproduction': 'mine', 'p_idempotency_key': 'k1',
                          'p_errors': [{'learner_form': 'x'}], 'p_scores': {'accuracy': 3},
                          'p_overall_band': 3, 'p_diff': [], 'p_grader_trace': {'tier': 'tier2'}}
        json.dumps(params)  # what PostgREST receives must serialise

    def test_save_graded_submission_says_false_for_an_already_graded_submission(self):
        db = _rpc_store()
        _winner_persists(db)
        out = atomic_save.save_graded_submission(
            db, submission_id=SID, reproduction='mine', idempotency_key=None, error_rows=[],
            scores={}, overall_band=3, diff=[], grader_trace={})
        assert out is False

    def test_save_graded_submission_says_none_when_not_deployed(self):
        out = atomic_save.save_graded_submission(
            _rpc_store(deployed=False), submission_id=SID, reproduction='mine', idempotency_key=None,
            error_rows=[], scores={}, overall_band=3, diff=[], grader_trace={})
        assert out is None

    @pytest.mark.parametrize('data', [{}, {'saved': None}, {'saved': 1}, {'saved': 'true'}])
    def test_a_result_without_a_real_saved_flag_is_not_read_as_already_graded(self, data):
        class DB:
            def rpc(self, name, params):
                return _Call(lambda: data)
        with pytest.raises(RuntimeError, match='unusable result'):
            atomic_save.save_graded_submission(
                DB(), submission_id=SID, reproduction='r', idempotency_key=None, error_rows=[],
                scores={}, overall_band=3, diff=[], grader_trace={})

    def test_save_repair_session(self):
        class DB:
            def rpc(self, name, params):
                assert name == 'dt_save_repair_session' and set(params) == {'p_session', 'p_items'}
                return _Call(lambda: {'session': {'id': 12, 'submission_id': 5}, 'created': True,
                                      'items_inserted': 1})
        assert atomic_save.save_repair_session(DB(), {'submission_id': 5}, [{'step_order': 0}]) == {
            'id': 12, 'submission_id': 5}
        assert atomic_save.save_repair_session(RpcStore({}, deployed=False), {}, []) is None

    @pytest.mark.parametrize('session', [None, {}, {'id': '12'}, 'x'])
    def test_save_repair_session_refuses_an_unusable_session_row(self, session):
        class DB:
            def rpc(self, name, params):
                return _Call(lambda: {'session': session})
        with pytest.raises(RuntimeError, match='unusable session row'):
            atomic_save.save_repair_session(DB(), {}, [])


# ---------------------------------------------------------------------------
# _persist_grade
# ---------------------------------------------------------------------------

class TestPersistGrade:
    def test_one_rpc_writes_the_reproduction_the_errors_and_the_grade(self):
        db = _rpc_store()
        _no_table_writes(db)

        assert dt_routes._persist_grade(db, SID, 'my attempt', 'idem-1', _contract(3, 'MINE')) is True

        (name, params), = db.rpc_calls
        assert name == 'dt_save_graded_submission'
        assert params['p_reproduction'] == 'my attempt' and params['p_idempotency_key'] == 'idem-1'
        assert params['p_overall_band'] == 3
        assert [e['learner_form'] for e in params['p_errors']] == ['MINE']
        assert all('submission_id' not in e for e in params['p_errors'])  # the function sets it
        json.dumps(params)
        assert _forms(db) == ['MINE'] and len(db.rows('dt_grade')) == 1
        assert db.rows('dt_submission')[0]['reproduction'] == 'my attempt'

    def test_a_repeat_sends_no_error_rows_and_keeps_its_errors_in_the_trace(self):
        db = _rpc_store()
        earlier = {'overall_band': 2, 'scores': {'accuracy': 2}, 'errors': []}

        assert dt_routes._persist_grade(db, SID, 'again', None, _contract(4, 'AGAIN'),
                                        repeat_of=earlier) is True

        (_, params), = db.rpc_calls
        assert params['p_errors'] == []
        repeat = params['p_grader_trace']['repeat']
        assert repeat['errors'] and repeat['errors'][0]['learner_form'] == 'AGAIN'
        assert db.rows('dt_error_instance') == []

    def test_a_submission_that_already_has_a_grade_is_left_untouched(self):
        db = _rpc_store()
        _winner_persists(db)
        before = copy.deepcopy(db.tables)

        assert dt_routes._persist_grade(db, SID, 'late', None, _contract(3, 'LOSER')) is False

        assert db.tables == before

    def test_an_rpc_error_other_than_missing_function_raises_and_writes_nothing_else(self):
        db = _rpc_store()
        db.fail_with = RuntimeError('canceling statement due to statement timeout')
        _no_table_writes(db)

        with pytest.raises(RuntimeError, match='statement timeout'):
            dt_routes._persist_grade(db, SID, 'mine', None, _contract(3, 'MINE'))

        assert db.rows('dt_grade') == [] and db.rows('dt_error_instance') == []

    def test_not_deployed_writes_statement_by_statement_as_before(self):
        db = _rpc_store(deployed=False)

        assert dt_routes._persist_grade(db, SID, 'mine', 'k', _contract(3, 'MINE')) is True

        assert [n for n, _ in db.rpc_calls] == ['dt_save_graded_submission']
        assert _forms(db) == ['MINE'] and len(db.rows('dt_grade')) == 1
        assert db.rows('dt_submission')[0]['reproduction'] == 'mine'
        assert db.rows('dt_submission')[0]['idempotency_key'] == 'k'

    def test_switched_off_does_not_ask_the_database(self, monkeypatch):
        monkeypatch.setenv('DT_TRANSACTIONAL_SAVE', 'off')
        db = _rpc_store()

        assert dt_routes._persist_grade(db, SID, 'mine', None, _contract(3, 'MINE')) is True

        assert db.rpc_calls == [] and _forms(db) == ['MINE']


# ---------------------------------------------------------------------------
# The submit route
# ---------------------------------------------------------------------------

@pytest.fixture
def wired(app, monkeypatch):
    db = _rpc_store()
    app.supabase_service = db
    state = {'store': db, 'grade_calls': 0, 'during_grade': None, 'assets': []}

    def _grade(_db, **kwargs):
        state['grade_calls'] += 1
        if state['during_grade']:
            state['during_grade']()
        return _contract(3, 'LOSER')

    monkeypatch.setattr(dt_routes, 'grade_submission', _grade)
    monkeypatch.setattr(dt_routes, 'credit_study_time', lambda *a, **k: None)
    monkeypatch.setattr(dt_routes, '_persist_grading_assets', lambda *a: state['assets'].append(a))
    monkeypatch.setattr(repair_hooks, 'for_cached',
                        lambda _db, uid, sid, c: {**c, 'answered_by': 'cached'})
    monkeypatch.setattr(repair_hooks, 'after_grade',
                        lambda _db, **kw: {**kw['contract'], 'answered_by': 'fresh'})
    return state


def _post(client, headers):
    return client.post(f'/api/dual-translation/{SID}/submit', headers=headers,
                       json={'reproduction': 'my attempt'})


class TestSubmitRoute:
    def test_a_first_submit_is_graded_and_saved_by_one_rpc(self, client, auth_headers, wired):
        db = wired['store']

        resp = _post(client, auth_headers)

        assert resp.status_code == 200, resp.data
        assert json.loads(resp.data)['answered_by'] == 'fresh'
        assert [n for n, _ in db.rpc_calls] == ['dt_save_graded_submission']
        assert _forms(db) == ['LOSER'] and len(db.rows('dt_grade')) == 1
        assert len(wired['assets']) == 1  # this request's grading-call assets are stored

    def test_the_loser_of_a_concurrent_submit_is_answered_with_the_stored_grade(
            self, client, auth_headers, wired):
        """The other request stored its grade while this one was grading: the function reports
        saved=false and writes nothing, not even this request's reproduction."""
        db = wired['store']
        wired['during_grade'] = lambda: _winner_persists(db)

        loser = _post(client, auth_headers)

        assert loser.status_code == 200, loser.data
        body = json.loads(loser.data)
        assert body['answered_by'] == 'cached' and body['overall_band'] == 2
        assert _forms(db) == ['WINNER'] and len(db.rows('dt_grade')) == 1
        assert db.rows('dt_submission')[0]['reproduction'] == ''
        assert wired['assets'] == []

        wired['during_grade'] = None
        resubmit = _post(client, auth_headers)
        assert json.loads(resubmit.data) == body
        assert wired['grade_calls'] == 1

    def test_a_failed_save_leaves_nothing_and_the_retry_grades_again(self, client, auth_headers, wired):
        db = wired['store']
        db.fail_with = RuntimeError('connection reset')

        first = _post(client, auth_headers)

        assert first.status_code == 500
        assert db.rows('dt_grade') == [] and db.rows('dt_error_instance') == []

        db.fail_with = None
        retry = _post(client, auth_headers)

        assert retry.status_code == 200 and wired['grade_calls'] == 2
        assert _forms(db) == ['LOSER'] and len(db.rows('dt_grade')) == 1

    def test_not_deployed_the_route_works_as_before(self, client, auth_headers, wired):
        wired['store'].deployed = False

        resp = _post(client, auth_headers)

        assert resp.status_code == 200 and json.loads(resp.data)['answered_by'] == 'fresh'
        assert _forms(wired['store']) == ['LOSER'] and len(wired['store'].rows('dt_grade')) == 1

    def test_a_reported_loss_with_no_readable_grade_is_an_error(self, client, auth_headers, wired, monkeypatch):
        monkeypatch.setattr(dt_routes, '_persist_grade', lambda *a, **k: False)
        monkeypatch.setattr(dt_routes, '_cached_grade', lambda db, sid: None)

        assert _post(client, auth_headers).status_code == 500


# ---------------------------------------------------------------------------
# Guided repair: the session and its items
# ---------------------------------------------------------------------------

class RepairRpcDB:
    """dt_save_repair_session over the repair tests' FakeStore, with the SQL's rules: an existing
    session for the submission is returned as it is; items are inserted only while it has none."""

    def __init__(self, fs, deployed=True):
        self.fs, self.deployed, self.calls = fs, deployed, []

    def rpc(self, name, params):
        self.calls.append((name, copy.deepcopy(params)))

        def run():
            if not self.deployed:
                raise NotDeployed(name)
            existing = next((s for s in self.fs.sessions.values()
                             if s['submission_id'] == params['p_session']['submission_id']), None)
            session = self.fs.insert_session(self, params['p_session'])
            inserted = 0
            if not self.fs.get_items(self, session['id']) and params['p_items']:
                inserted = len(self.fs.insert_items(
                    self, [{**row, 'session_id': session['id']} for row in params['p_items']]))
            return {'session': session, 'created': existing is None, 'items_inserted': inserted}
        return _Call(run)


def _after_grade(scenario, db, rows=None):  # noqa: F811
    rows = error_rows() if rows is None else rows
    scenario.store.errors[9001] = rows
    sub = {k: scenario.store.submissions[9001][k] for k in ('id', 'user_id', 'passage_id', 'l1_language_id')}
    return repair_hooks.after_grade(db, user_id=USER, submission_row=sub,
                                    passage=scenario.store.passages[9], contract=contract_for(rows),
                                    reproduction=REPRO)


class TestRepairSession:
    def test_the_session_and_its_items_go_in_one_call(self, scenario):  # noqa: F811
        db = RepairRpcDB(scenario.store)

        resp = _after_grade(scenario, db)

        (name, params), = db.calls
        assert name == 'dt_save_repair_session'
        assert params['p_session']['submission_id'] == 9001
        assert params['p_items'] and all('session_id' not in row for row in params['p_items'])
        json.dumps(params)
        session, = scenario.store.sessions.values()
        items = scenario.store.get_items(db, session['id'])
        assert len(items) == len(params['p_items']) and all(i['session_id'] == session['id'] for i in items)
        assert resp['repair']['status'] == 'open'

    def test_the_response_is_the_same_as_without_the_function(self, scenario):  # noqa: F811
        with_rpc = _after_grade(scenario, RepairRpcDB(scenario.store))

        scenario.store.sessions.clear()
        scenario.store.items.clear()
        without = _after_grade(scenario, None)

        def shape(resp):
            return json.loads(json.dumps(resp), object_hook=lambda d: {
                k: v for k, v in d.items() if k not in ('id', 'session_id', 'item_id')})
        assert shape(with_rpc) == shape(without)

    def test_a_second_call_returns_the_session_and_adds_no_items(self, scenario):  # noqa: F811
        db = RepairRpcDB(scenario.store)
        _after_grade(scenario, db)
        n_items = len(scenario.store.items)

        _after_grade(scenario, db)

        assert len(scenario.store.sessions) == 1 and len(scenario.store.items) == n_items

    def test_not_deployed_it_inserts_the_session_then_the_items_as_before(self, scenario):  # noqa: F811
        db = RepairRpcDB(scenario.store, deployed=False)

        resp = _after_grade(scenario, db)

        assert [n for n, _ in db.calls] == ['dt_save_repair_session']
        session, = scenario.store.sessions.values()
        assert scenario.store.get_items(db, session['id']) and resp['repair']['status'] == 'open'

    def test_a_failure_in_the_function_serves_the_full_result_without_a_session(self, scenario):  # noqa: F811
        class Broken(RepairRpcDB):
            def rpc(self, name, params):
                def run():
                    raise RuntimeError('deadlock detected')
                return _Call(run)

        resp = _after_grade(scenario, Broken(scenario.store))

        assert 'repair' not in resp and scenario.store.sessions == {} and scenario.store.items == {}

