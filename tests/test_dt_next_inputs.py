"""GET /api/dual-translation/next — the read bundle (TASK-990), re-serve
(TASK-989), start any time (untaken tests), open-submission reuse and retired
windows (TASK-991), and the recording of repeats at submit.

The fake DB answers ``dt_next_inputs`` from tests/_dt_next_inputs_mirror.py.
"""

import json

import pytest

import routes.dual_translation as dt_routes
from services.dimension_service import DimensionService
from tests.test_dual_translation_next_selection import (
    EN, JA, JA_TEST, UNTAKEN_JA_TEST, USER, ZH_TEST, ZH_WINDOWS,
    _TableDB, _grade, _tables,
)


@pytest.fixture(autouse=True)
def _retries_not_due(monkeypatch):
    """The fake DB stamps grades 2026-11-16, long past the retry wait; the
    tests here are about new windows and re-serve, so the wait is stretched
    until no retry is due. The retry test restores the production wait."""
    monkeypatch.setattr(dt_routes, 'DT_RETRY_AFTER_HOURS', 10 ** 7)


def _choose_via(db, l2, **kw):
    inputs = dt_routes._next_inputs(db, USER, l2)
    return dt_routes._choose_next(db, USER, inputs.l1, inputs.l2, inputs=inputs, **kw), inputs


def test_untaken_order_follows_the_learner_level():
    """Two untaken tests: the one whose ELO is nearer the learner's comes first."""
    tables = _tables(test_attempts=[])
    near = 'dddddddd-0000-0000-0000-000000000004'
    tables['tests'].append({'id': near, 'language_id': JA, 'difficulty': 4, 'transcript_hash': 'hn',
                            'is_active': True, '_elo': 10})
    for t in tables['tests']:
        if t['id'] in (JA_TEST, UNTAKEN_JA_TEST):
            t['_elo'] = 300
    tables['test_sentences'] += [
        {'id': 800 + i, 'test_id': near, 'idx': i, 'l2_text': s, 'token_start': None, 'token_end': None,
         'transcript_hash': 'hn'} for i, s in enumerate(['近い。', 'テストです。'])]
    tables['test_sentence_references'] += [
        {'sentence_id': 800 + i, 'l1_language_id': EN, 'l1_text': s, 'tightness': 0.9,
         'review_verdict': 'pass', 'is_active': True} for i, s in enumerate(['Near.', 'A test.'])]
    choice, _ = _choose_via(_TableDB(tables), JA)
    assert choice == {'kind': 'range', 'test_id': near, 'start': 0, 'end': 1, 'untaken': True}


# ---------------------------------------------------------------------------
# Route: round trips, open submission reuse, re-serve, scope, retired
# ---------------------------------------------------------------------------

@pytest.fixture
def rpc_app(app, monkeypatch):
    db = _TableDB(_tables())
    app.supabase_service = db
    monkeypatch.setattr(DimensionService, 'get_language_code',
                        classmethod(lambda cls, lid: {1: 'zh', 2: 'en', 3: 'ja'}.get(lid)))
    monkeypatch.setattr(dt_routes, 'get_active_rubric', lambda db: {'band_descriptors': {}})
    return db


def _next(client, headers, query):
    resp = client.get(f'/api/dual-translation/next?{query}', headers=headers)
    return resp.status_code, json.loads(resp.data)


def _window_of(db, data):
    """(test id, start, end) of the passage a GET /next answer served."""
    p = next(p for p in db.tables['dt_passage'] if p['id'] == data['passage_id'])
    return str(p['source_ref_id']), p['sentence_start'], p['sentence_end']


class TestRoundTrips:

    def test_new_window_is_three_round_trips(self, client, auth_headers, rpc_app):
        rpc_app.reads.clear()
        status, data = _next(client, auth_headers, 'language_id=3')
        assert status == 200 and data['source'] == 'sentence_refs'
        assert data['l1_text'] == 'It is sunny today. I went to the park.'
        # one bundle read, one dt_passage insert, one dt_submission insert
        assert rpc_app.reads == ['rpc:dt_next_inputs']
        assert [name for name, _ in rpc_app.inserts] == ['dt_passage', 'dt_submission']
        assert rpc_app.round_trips() == 3

    def test_reopening_an_unstarted_passage_reuses_its_submission(self, client, auth_headers, rpc_app):
        """TASK-991: a passage that was shown and neither translated nor skipped is
        resumed: reloading creates no new rows and serves the same passage."""
        _, first = _next(client, auth_headers, 'language_id=1')
        _, second = _next(client, auth_headers, 'language_id=1')
        _, third = _next(client, auth_headers, 'language_id=1')
        subs = rpc_app.tables['dt_submission']
        assert len(subs) == 1
        assert second['submission_id'] == third['submission_id'] == first['submission_id']
        assert second['resumed'] is True and 'resumed' not in first
        assert first['source'] == 'sentence_refs' and _window_of(rpc_app, first)[0] == ZH_TEST
        assert rpc_app.round_trips() == 3 + 1 + 1  # a resume needs only the bundle read

    def test_skip_moves_on_and_a_skipped_passage_never_comes_back(self, client, auth_headers, rpc_app):
        _, first = _next(client, auth_headers, 'language_id=1')
        resp = client.post(f"/api/dual-translation/{first['submission_id']}/skip", headers=auth_headers)
        assert resp.status_code == 200
        _, second = _next(client, auth_headers, 'language_id=1')
        assert second['submission_id'] != first['submission_id'] and 'resumed' not in second
        # the second one is now the current passage
        assert _next(client, auth_headers, 'language_id=1')[1]['submission_id'] == second['submission_id']
        # skip it too: nothing unseen is left and a skipped passage is not served
        # again (2026-11-30), so there is nothing to serve
        client.post(f"/api/dual-translation/{second['submission_id']}/skip", headers=auth_headers)
        status, data = _next(client, auth_headers, 'language_id=1')
        assert status == 404 and data['error_code'] == dt_routes.NO_PASSAGES
        for sub in rpc_app.tables['dt_submission']:
            assert sub.get('skipped_at')                      # still skipped, none reopened
        assert len(rpc_app.tables['dt_submission']) == 2

    def test_a_passage_got_wrong_is_retried_through_the_route(self, client, auth_headers, rpc_app, monkeypatch):
        monkeypatch.setattr(dt_routes, 'DT_RETRY_AFTER_HOURS', 20)
        _, first = _next(client, auth_headers, 'language_id=1')
        sub = next(s for s in rpc_app.tables['dt_submission'] if s['id'] == first['submission_id'])
        rpc_app.tables['dt_grade'].append({'id': 9001, 'submission_id': sub['id'], 'overall_band': 2,
                                           'created_at': '2026-11-01T00:00:00+00:00'})
        status, again = _next(client, auth_headers, 'language_id=1')
        assert status == 200 and again['retry'] is True
        assert again['passage_id'] == first['passage_id']
        assert again['repeat_of'] == {'graded_at': '2026-11-01T00:00:00+00:00', 'band': 2}
        assert again['submission_id'] != first['submission_id']      # a fresh submission to answer

    def test_skip_refuses_other_users_and_translated_submissions(self, client, auth_headers, rpc_app):
        _, first = _next(client, auth_headers, 'language_id=1')
        row = next(s for s in rpc_app.tables['dt_submission'] if s['id'] == first['submission_id'])
        _grade(rpc_app, row)
        resp = client.post(f"/api/dual-translation/{first['submission_id']}/skip", headers=auth_headers)
        assert resp.status_code == 409 and row.get('skipped_at') is None
        row['user_id'] = '00000000-0000-0000-0000-00000000dead'
        resp = client.post(f"/api/dual-translation/{first['submission_id']}/skip", headers=auth_headers)
        assert resp.status_code == 404

    def test_a_failing_bundle_call_is_a_server_error(self, client, auth_headers, rpc_app):
        rpc_app.rpc_broken = True
        status, _ = _next(client, auth_headers, 'language_id=3')
        assert status == 500
        assert rpc_app.inserts == []


class TestReserve:

    def _finish_chinese(self, client, headers, db):
        served = []
        while True:
            status, data = _next(client, headers, 'language_id=1')
            if status == 404:
                return data, served
            sub = next(s for s in db.tables['dt_submission'] if s['id'] == data['submission_id'])
            assert _window_of(db, data)[0] == ZH_TEST
            served.append(sub['passage_id'])
            _grade(db, sub)

    def test_all_done_then_reserve_serves_the_least_recently_graded(self, client, auth_headers, rpc_app):
        data, served = self._finish_chinese(client, auth_headers, rpc_app)
        assert data['error_code'] == dt_routes.ALL_DONE and len(set(served)) == len(served) == len(ZH_WINDOWS)
        status, again = _next(client, auth_headers, 'language_id=1&reserve=1')
        assert status == 200
        sub = next(s for s in rpc_app.tables['dt_submission'] if s['id'] == again['submission_id'])
        assert sub['passage_id'] == served[0]  # graded first -> least recently graded
        assert again['repeat_of']['band'] == 3
        # the repeat is now the current passage: a plain call resumes it, as a repeat
        status, resumed = _next(client, auth_headers, 'language_id=1')
        assert status == 200 and resumed['submission_id'] == again['submission_id']
        assert resumed['repeat_of']['band'] == 3
        # once skipped, it is all done again
        client.post(f"/api/dual-translation/{again['submission_id']}/skip", headers=auth_headers)
        assert _next(client, auth_headers, 'language_id=1')[1]['error_code'] == dt_routes.ALL_DONE

    def test_reserve_does_not_preempt_fresh_content(self, client, auth_headers, rpc_app):
        status, data = _next(client, auth_headers, 'language_id=1&reserve=1')
        assert status == 200 and 'repeat_of' not in data


class TestScopeAndUntaken:

    def test_untaken_test_is_flagged_in_the_answer(self, client, auth_headers, rpc_app):
        rpc_app.tables['test_attempts'] = []
        status, data = _next(client, auth_headers, 'language_id=3')
        assert status == 200 and data['from_untaken_test'] is True

    def test_test_id_limits_the_choice_to_that_test(self, client, auth_headers, rpc_app):
        status, data = _next(client, auth_headers, f'language_id=3&test_id={UNTAKEN_JA_TEST}')
        assert status == 200 and data['from_untaken_test'] is True
        passage = next(p for p in rpc_app.tables['dt_passage'] if p['id'] == data['passage_id'])
        assert passage['source_ref_id'] == UNTAKEN_JA_TEST

    def test_test_id_uses_the_tests_own_language(self, client, auth_headers, rpc_app):
        """Review 2026-11-17: the preview page links /dual-translation?test_id=
        and the page sends the SELECTED study language, which may be another
        one (a Japanese test while Chinese is selected): the test decides."""
        status, data = _next(client, auth_headers, f'language_id=1&test_id={UNTAKEN_JA_TEST}')
        assert status == 200
        passage = next(p for p in rpc_app.tables['dt_passage'] if p['id'] == data['passage_id'])
        assert passage['source_ref_id'] == UNTAKEN_JA_TEST

    def test_unknown_test_id_is_no_passages(self, client, auth_headers, rpc_app):
        status, data = _next(client, auth_headers,
                             'language_id=3&test_id=00000000-0000-4000-8000-00000000abcd')
        assert status == 404 and data['error_code'] == dt_routes.NO_PASSAGES

    def test_test_id_must_be_a_uuid(self, client, auth_headers, rpc_app):
        assert _next(client, auth_headers, 'language_id=3&test_id=../x')[0] == 400

    def test_no_language_and_no_attempts_is_no_passages(self, client, auth_headers, rpc_app):
        rpc_app.tables['test_attempts'] = []
        status, data = _next(client, auth_headers, '')
        assert status == 404 and data['error_code'] == dt_routes.NO_PASSAGES


class TestRetiredWindows:

    def _retire(self, db, start, end):
        db.tables['dt_passage'].append({
            'id': 90, 'l2_language_id': JA, 'source_kind': 'test_transcript', 'source_ref_id': JA_TEST,
            'l2_text': '...', 'age_tier': 3, 'status': 'retired', 'sentence_start': start, 'sentence_end': end})

    def test_next_never_opens_a_retired_window(self, client, auth_headers, rpc_app):
        self._retire(rpc_app, 0, 1)
        status, data = _next(client, auth_headers, 'language_id=3')
        assert status == 200
        passage = next(p for p in rpc_app.tables['dt_passage'] if p['id'] == data['passage_id'])
        assert passage['status'] == 'active' and passage['sentence_start'] >= 2

    def test_open_range_passage_refuses_a_retired_range(self, app, rpc_app):
        self._retire(rpc_app, 0, 1)
        with app.test_request_context():
            response, status = dt_routes.open_range_passage(
                rpc_app, 'test-user-id-123', JA_TEST, 0, 1, EN, [])
            body = json.loads(response.get_data(as_text=True))
        assert status == 409
        assert body['error_code'] == 'PASSAGE_RETIRED'
        assert rpc_app.tables['dt_submission'] == []


class TestTestAvailable:

    def test_available_for_a_test_with_a_window(self, client, auth_headers, rpc_app):
        resp = client.get(f'/api/dual-translation/test-available?test_id={UNTAKEN_JA_TEST}', headers=auth_headers)
        assert resp.status_code == 200
        assert json.loads(resp.data)['available'] is True

    def test_not_available_once_the_test_is_translated_in_full(self, client, auth_headers,
                                                               rpc_app, monkeypatch):
        monkeypatch.setattr(dt_routes, '_choose_next',
                            lambda *a, **k: {'kind': 'none', 'all_done': True})
        resp = client.get(f'/api/dual-translation/test-available?test_id={JA_TEST}', headers=auth_headers)
        assert json.loads(resp.data)['available'] is False

    def test_not_available_without_references(self, client, auth_headers, rpc_app):
        rpc_app.tables['test_sentence_references'] = []
        resp = client.get(f'/api/dual-translation/test-available?test_id={JA_TEST}', headers=auth_headers)
        assert json.loads(resp.data)['available'] is False

    def test_unknown_test_is_404(self, client, auth_headers, rpc_app):
        resp = client.get('/api/dual-translation/test-available?test_id=eeeeeeee-0000-0000-0000-000000000009',
                          headers=auth_headers)
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Submit: a repeat is graded but kept out of the aggregates
# ---------------------------------------------------------------------------

_CONTRACT = {
    'scores': {'accuracy': 3}, 'overall_band': 3, 'diff': [],
    'errors': [{'span_reproduction': [0, 1], 'span_reference': [0, 1], 'category': 'lexical',
                'subtype': 'word_choice', 'source': 'intralingual', 'severity': 'minor',
                'learner_form': '今', 'corrected_form': '今', 'explanation': 'why', 'confidence': 0.9,
                'is_mistake': False}],
    'grader_trace': {'tier': 'single_call', 'tokens': {'in': 1, 'out': 1}},
}


@pytest.fixture
def graded_app(rpc_app, monkeypatch):
    calls = {'repair': 0, 'bkt': 0}
    monkeypatch.setattr(dt_routes, 'grade_submission', lambda db, **kw: json.loads(json.dumps(_CONTRACT)))
    monkeypatch.setattr(dt_routes, '_tokens_used_today', lambda db, uid: 0)
    monkeypatch.setattr(dt_routes, 'credit_study_time', lambda *a, **k: None)

    def _repair(db, contract, **kw):
        calls['repair'] += 1
        return contract
    monkeypatch.setattr(dt_routes.repair_hooks, 'after_grade', _repair)
    monkeypatch.setattr(dt_routes, '_record_target_word_evidence',
                        lambda *a, **k: calls.__setitem__('bkt', calls['bkt'] + 1))
    rpc_app.calls = calls
    return rpc_app


def _submit(client, headers, sub_id, text='今日は晴れです。'):
    resp = client.post(f'/api/dual-translation/{sub_id}/submit', headers=headers, json={'reproduction': text})
    return resp.status_code, json.loads(resp.data)


class TestRepeatSubmission:

    def test_first_grade_is_aggregated_the_repeat_is_not(self, client, auth_headers, graded_app):
        db = graded_app
        _, first = _next(client, auth_headers, 'language_id=3')
        status, graded = _submit(client, auth_headers, first['submission_id'])
        assert status == 200 and 'repeat_of' not in graded
        assert len(db.tables['dt_error_instance']) == 1 and db.calls['repair'] == 1

        # Serve the same window again (as reserve would) and grade it.
        repeat = db.table('dt_submission').insert({
            'user_id': USER, 'passage_id': first['passage_id'], 'l1_language_id': EN, 'reproduction': '',
        }).execute().data[0]
        status, again = _submit(client, auth_headers, repeat['id'])

        assert status == 200
        assert again['repeat_of']['of_submission_id'] == first['submission_id']
        assert again['repeat_of']['band'] is None or isinstance(again['repeat_of']['band'], int)
        assert len(db.tables['dt_error_instance']) == 1  # no rows for the repeat
        assert db.calls['repair'] == 1                   # no guided-repair session
        grade = next(g for g in db.tables['dt_grade'] if g['submission_id'] == repeat['id'])
        assert grade['grader_trace']['repeat']['of_submission_id'] == first['submission_id']
        assert [e['subtype'] for e in grade['grader_trace']['repeat']['errors']] == ['word_choice']

        # The cached grade still shows the repeat's errors and marks it.
        _, cached = _submit(client, auth_headers, repeat['id'])
        assert cached['repeat_of']['of_submission_id'] == first['submission_id']
        assert [e['subtype'] for e in cached['errors']] == ['word_choice']
        assert 'repeat' not in cached['grader_trace']

    def test_repeat_with_target_words_still_records_the_prestudy_produce(
        self, client, auth_headers, graded_app, monkeypatch,
    ):
        """Review 2026-11-17: prestudy Produce picks its window by primed senses,
        not by what the learner already translated, so a Produce on a window
        first met through GET /next is a repeat. The prime session must still
        get its Produce result (and follow-ups); only BKT evidence is skipped."""
        import services.prestudy as prestudy
        produced = []
        monkeypatch.setattr(prestudy, 'record_produce', lambda db, uid, test_id, lang, sub_id, rows:
                            produced.append((test_id, sub_id, len(rows))) or 0)
        with_targets = json.loads(json.dumps(_CONTRACT))
        with_targets['target_words'] = [{'sense_id': 7, 'status': 'omitted'}]
        monkeypatch.setattr(dt_routes, 'grade_submission', lambda db, **kw: json.loads(json.dumps(with_targets)))
        db = graded_app
        _, first = _next(client, auth_headers, 'language_id=3')
        _submit(client, auth_headers, first['submission_id'])
        assert db.calls['bkt'] == 1 and len(produced) == 1
        repeat = db.table('dt_submission').insert({
            'user_id': USER, 'passage_id': first['passage_id'], 'l1_language_id': EN, 'reproduction': '',
        }).execute().data[0]
        status, again = _submit(client, auth_headers, repeat['id'])
        assert status == 200 and again['repeat_of']
        assert db.calls['bkt'] == 1                       # no evidence from the repeat
        assert [p[1] for p in produced] == [first['submission_id'], repeat['id']]

    def test_reproduction_is_cleaned_and_capped(self, client, auth_headers, graded_app):
        _, first = _next(client, auth_headers, 'language_id=3')
        status, body = _submit(client, auth_headers, first['submission_id'], 'x' * 2001)
        assert status == 400 and body['error_code'] == 'REPRODUCTION_TOO_LONG'
        status, _ = _submit(client, auth_headers, first['submission_id'], '​\x00 ﻿')
        assert status == 400
        status, _ = _submit(client, auth_headers, first['submission_id'], '今日は\x00晴れです。')
        sub = next(s for s in graded_app.tables['dt_submission'] if s['id'] == first['submission_id'])
        assert status == 200 and sub['reproduction'] == '今日は晴れです。'

    def test_malformed_grade_is_not_stored(self, client, auth_headers, graded_app, monkeypatch):
        bad = json.loads(json.dumps(_CONTRACT))
        bad['overall_band'] = 6
        monkeypatch.setattr(dt_routes, 'grade_submission', lambda db, **kw: bad)
        _, first = _next(client, auth_headers, 'language_id=3')
        status, body = _submit(client, auth_headers, first['submission_id'])
        assert status == 200 and body['provisional'] is True
        assert graded_app.tables.get('dt_grade', []) == []


class TestWindowsOverHttp:

    def test_windows_resume_and_skip(self, client, auth_headers, rpc_app):
        _, first = _next(client, auth_headers, 'language_id=3')
        assert first['source'] == 'sentence_refs'
        _, again = _next(client, auth_headers, 'language_id=3')
        assert again['submission_id'] == first['submission_id'] and again['resumed'] is True
        resp = client.post(f"/api/dual-translation/{first['submission_id']}/skip", headers=auth_headers)
        assert resp.status_code == 200
        _, second = _next(client, auth_headers, 'language_id=3')
        assert second['submission_id'] != first['submission_id']
