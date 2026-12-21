"""Grading-provider refusals (investigation point 6).

When the grading provider refuses the call — OpenRouter 403 key limit, 402 no
credits, 401 bad key, 429 daily quota — every grader path used to swallow the
error and the submit route returned an empty provisional grade ("Grading didn't
finish", which invites a retry that can never succeed). Now:

* ``services.dual_translation.provider_errors`` classifies those errors and
  records, per grading request, what each model call did;
* the grader call site (single-call ``_attempt``) reports into that record;
* the submit route returns 503 ``GRADING_UNAVAILABLE`` and saves nothing when
  a refusal happened and no model answered at all.
"""

import contextvars
import json
import logging
import threading

import httpx
import openai
import pytest

import routes.dual_translation as dt_routes
from config import Config
from services.dimension_service import DimensionService
from services.dual_translation import grader_cascade, provider_errors, single_call_grader as scg, tier0
from tests.test_dual_translation_single_call_grader import (
    EN_GOLD, EN_TENSE, RUBRIC_V6, TAXONOMY_V6, _NoDB,
)

LANG_CODES = {1: 'zh', 2: 'en', 3: 'ja'}
_URL = 'https://openrouter.ai/api/v1/chat/completions'


def _status_error(cls, status, message, body=None):
    response = httpx.Response(status, request=httpx.Request('POST', _URL))
    return cls(f"Error code: {status} - {message}", response=response,
               body=body if body is not None else {'error': {'message': message, 'code': status}})


def key_limit():
    return _status_error(openai.PermissionDeniedError, 403, 'Key limit exceeded (total limit)')


def no_credits():
    return _status_error(openai.APIStatusError, 402, 'Insufficient credits')


def bad_key():
    return _status_error(openai.AuthenticationError, 401, 'No auth credentials found')


def daily_quota():
    return _status_error(
        openai.RateLimitError, 429,
        'Rate limit exceeded: free-models-per-day. Add 10 credits to unlock 1000 free model requests per day',
    )


def per_minute():
    return _status_error(openai.RateLimitError, 429, 'Rate limit exceeded: free-models-per-min.')


def timeout():
    return openai.APITimeoutError(request=httpx.Request('POST', _URL))


def server_error():
    return _status_error(openai.InternalServerError, 500, 'Internal Server Error')


# ---------------------------------------------------------------------------
# classify
# ---------------------------------------------------------------------------

class TestClassify:

    @pytest.mark.parametrize('make, status, kind', [
        (key_limit, 403, provider_errors.KIND_FORBIDDEN),
        (no_credits, 402, provider_errors.KIND_CREDITS),
        (bad_key, 401, provider_errors.KIND_AUTH),
        (daily_quota, 429, provider_errors.KIND_QUOTA),
    ])
    def test_refusals(self, make, status, kind):
        refusal = provider_errors.classify(make(), slug='m/x:free', role='primary')
        assert refusal is not None
        assert (refusal.status, refusal.kind, refusal.slug, refusal.role) == (status, kind, 'm/x:free', 'primary')
        assert str(status) in refusal.message

    @pytest.mark.parametrize('make', [per_minute, timeout, server_error,
                                      lambda: RuntimeError('503 upstream overloaded'),
                                      lambda: ValueError('bad json')])
    def test_transient_and_other_failures_are_not_refusals(self, make):
        assert provider_errors.classify(make()) is None

    def test_moderation_403_is_not_a_refusal(self):
        exc = _status_error(openai.PermissionDeniedError, 403, 'Input was flagged by moderation')
        assert provider_errors.classify(exc) is None

    def test_quota_wording_in_the_body_only(self):
        exc = _status_error(openai.RateLimitError, 429, 'Rate limit exceeded',
                            body={'error': {'message': 'Rate limit exceeded',
                                            'metadata': {'raw': 'daily quota reached'}}})
        assert provider_errors.classify(exc).kind == provider_errors.KIND_QUOTA

    def test_message_is_capped(self):
        exc = _status_error(openai.PermissionDeniedError, 403, 'x' * 2000)
        assert len(provider_errors.classify(exc).message) <= 300


# ---------------------------------------------------------------------------
# recorder
# ---------------------------------------------------------------------------

class TestRecorder:

    def test_outside_capture_notes_are_no_ops(self):
        assert provider_errors.note_failure(key_limit()) is not None
        provider_errors.note_answer()

    def test_refused_without_answer(self):
        with provider_errors.capture() as calls:
            provider_errors.note_failure(key_limit(), slug='a', role='primary')
            provider_errors.note_failure(key_limit(), slug='b', role='fallback')
        assert calls.refused_without_answer()
        assert [r['slug'] for r in calls.summary()] == ['a', 'b']

    def test_an_answer_means_not_refused(self):
        with provider_errors.capture() as calls:
            provider_errors.note_failure(key_limit(), slug='a')
            provider_errors.note_answer(slug='b')
        assert not calls.refused_without_answer()

    def test_transient_failures_only_are_not_refused(self):
        with provider_errors.capture() as calls:
            provider_errors.note_failure(timeout())
            provider_errors.note_failure(per_minute())
        assert not calls.refused_without_answer()
        assert calls.failed == 2

    def test_nested_captures_are_independent(self):
        with provider_errors.capture() as outer:
            with provider_errors.capture() as inner:
                provider_errors.note_failure(key_limit())
            provider_errors.note_answer()
        assert inner.refused_without_answer()
        assert not outer.refused_without_answer() and outer.refusals == []

    def test_copied_context_in_a_worker_thread_records_into_the_same_capture(self):
        with provider_errors.capture() as calls:
            ctx = contextvars.copy_context()
            t = threading.Thread(target=ctx.run, args=(provider_errors.note_failure, key_limit()))
            t.start()
            t.join()
        assert len(calls.refusals) == 1


# ---------------------------------------------------------------------------
# Every grader path reports into the capture
# ---------------------------------------------------------------------------

@pytest.fixture
def v6(monkeypatch):
    monkeypatch.setattr(DimensionService, 'get_language_code', classmethod(lambda cls, lid: LANG_CODES.get(lid)))
    monkeypatch.setattr(grader_cascade, 'get_active_rubric', lambda db: RUBRIC_V6)
    monkeypatch.setattr(grader_cascade, 'get_active_taxonomy', lambda db: TAXONOMY_V6)
    monkeypatch.setattr(grader_cascade, 'get_active_rubric_version', lambda db: 6)
    monkeypatch.setattr(grader_cascade, 'get_active_taxonomy_version', lambda db: 6)
    monkeypatch.setattr(Config, 'DT_SINGLE_CALL_MODEL', 'primary/model:free')
    monkeypatch.setattr(Config, 'DT_SINGLE_CALL_FALLBACK_MODEL', 'fallback/model:free')
    monkeypatch.setattr(scg, '_log_call', lambda attempt, **kw: None)
    tier0.clear_cache()
    yield
    tier0.clear_cache()


def _raise(exc_factory):
    def _call(*a, **k):
        raise exc_factory()
    return _call


def _grade(**kwargs):
    return grader_cascade.grade_submission(
        _NoDB(), passage_id=1, gold_l2=EN_GOLD, reproduction=EN_TENSE,
        l2_language_id=2, l1_language_id=1, age_tier=3, **kwargs,
    )


class TestGraderPaths:

    def test_key_limit_on_the_primary_stops_the_chain(self, v6, monkeypatch):
        # Circuit breaker: a key-limit refusal on the primary dooms the
        # fallback (same OpenRouter key), so it is not called. The outcome is
        # the all-refused one: no grade.
        monkeypatch.setattr(scg, 'call_structured', _raise(key_limit))
        with provider_errors.capture() as calls:
            contract = _grade()
        assert contract.get('overall_band') is None  # what used to reach the learner
        assert calls.refused_without_answer()
        assert [r['role'] for r in calls.summary()] == ['primary']  # fallback not called
        assert contract['grader_trace']['single_call']['path'] == 'no_grade'

    def test_one_model_answering_is_not_unavailable(self, v6, monkeypatch):
        # A paid fallback: the free-models quota refusal does not doom it.
        monkeypatch.setattr(Config, 'DT_SINGLE_CALL_FALLBACK_MODEL', 'fallback/model')
        refused = {'n': 0}

        def _primary_refused_fallback_answers(*a, **k):
            refused['n'] += 1
            if refused['n'] == 1:
                raise daily_quota()
            return {'content': 'not json', 'tokens_in': 5, 'tokens_out': 5, 'cached_tokens': 0,
                    'reasoning_tokens': 0, 'cost_usd': 0.0, 'latency_s': 0.1,
                    'provider': 'p', 'finish_reason': 'stop'}

        monkeypatch.setattr(scg, 'call_structured', _primary_refused_fallback_answers)
        with provider_errors.capture() as calls:
            _grade()
        assert calls.refusals and calls.answered >= 1
        assert not calls.refused_without_answer()

    def test_transient_failure_is_not_a_refusal(self, v6, monkeypatch):
        monkeypatch.setattr(scg, 'call_structured', _raise(timeout))
        with provider_errors.capture() as calls:
            _grade()
        assert calls.refusals == [] and calls.failed == 2
        assert not calls.refused_without_answer()


# ---------------------------------------------------------------------------
# Circuit breaker: a refusal that dooms the remaining models stops the chain
# ---------------------------------------------------------------------------

def _generic_quota():
    return _status_error(openai.RateLimitError, 429, 'Daily quota reached for this model')


def _model_forbidden():
    return _status_error(openai.PermissionDeniedError, 403, 'Model access denied by provider')


class TestDoomsChain:
    """The narrow rule: key/account-level refusals doom the chain; per-model
    or ambiguous ones never short-circuit."""

    @pytest.mark.parametrize('make, remaining, dooms', [
        (bad_key, ['a/b'], True),                    # same key signs every call
        (bad_key, ['a/b:free'], True),               # free models need the key too
        (bad_key, [None], True),
        (key_limit, ['a/b:free'], True),             # key limit, named in message
        (_model_forbidden, ['a/b'], False),          # 403 not naming the key
        (no_credits, ['a/b'], True),                 # paid model, no credits
        (no_credits, ['a/b:free'], False),           # free model needs no credits
        (no_credits, ['a/b', 'c/d:free'], False),
        (no_credits, [None], False),                 # unresolved slug might be free
        (no_credits, [], False),
        (daily_quota, ['a/b:free'], True),           # free-models-per-day, all free left
        (daily_quota, ['a/b'], False),               # paid model is the way out
        (daily_quota, [None], False),
        (_generic_quota, ['a/b'], False),            # may be a per-model quota
        (_generic_quota, ['a/b:free'], False),
    ])
    def test_dooms_chain(self, make, remaining, dooms):
        refusal = provider_errors.classify(make(), slug='m/x', role='primary')
        assert refusal is not None
        assert provider_errors.dooms_chain(refusal, remaining) is dooms

    def test_circuit_open_needs_no_answer_yet(self):
        with provider_errors.capture() as calls:
            provider_errors.note_failure(bad_key(), slug='a', role='primary')
            assert calls.circuit_open(['b/c'])
            provider_errors.note_answer(slug='b', role='fallback')
            assert not calls.circuit_open(['c/d'])


class TestCircuitBreakerChain:

    def _counting(self, monkeypatch, single_exc):
        counts = {'single': []}

        def _single(slug, *a, **k):
            counts['single'].append(slug)
            raise single_exc()

        monkeypatch.setattr(scg, 'call_structured', _single)
        return counts

    def test_auth_refusal_calls_nothing_else(self, v6, monkeypatch):
        counts = self._counting(monkeypatch, bad_key)
        with provider_errors.capture() as calls:
            contract = _grade()
        assert counts == {'single': ['primary/model:free']}
        assert contract['overall_band'] is None and contract['provisional'] is True
        assert calls.refused_without_answer()

    def test_no_credits_with_a_paid_fallback_calls_nothing_else(self, v6, monkeypatch):
        monkeypatch.setattr(Config, 'DT_SINGLE_CALL_MODEL', 'primary/model')
        monkeypatch.setattr(Config, 'DT_SINGLE_CALL_FALLBACK_MODEL', 'fallback/model')
        counts = self._counting(monkeypatch, no_credits)
        contract = _grade()
        assert counts == {'single': ['primary/model']}
        assert contract['overall_band'] is None

    def test_no_credits_still_tries_a_free_fallback(self, v6, monkeypatch):
        # Fixture slugs are :free: the fallback still gets its turn — a
        # free model needs no credits.
        counts = self._counting(monkeypatch, no_credits)
        _grade()
        assert counts['single'] == ['primary/model:free', 'fallback/model:free']

    def test_free_quota_skips_a_free_fallback(self, v6, monkeypatch):
        counts = self._counting(monkeypatch, daily_quota)
        with provider_errors.capture() as calls:
            contract = _grade()
        assert counts['single'] == ['primary/model:free']  # free fallback doomed too
        assert contract['overall_band'] is None
        assert calls.refused_without_answer()

    def test_free_quota_still_tries_a_paid_fallback(self, v6, monkeypatch):
        monkeypatch.setattr(Config, 'DT_SINGLE_CALL_FALLBACK_MODEL', 'fallback/model')
        counts = self._counting(monkeypatch, daily_quota)
        _grade()
        assert counts['single'] == ['primary/model:free', 'fallback/model']

    @pytest.mark.parametrize('make', [_generic_quota, _model_forbidden, timeout, per_minute])
    def test_ambiguous_and_ordinary_failures_fall_through(self, v6, monkeypatch, make):
        counts = self._counting(monkeypatch, make)
        _grade()
        assert counts['single'] == ['primary/model:free', 'fallback/model:free']


# ---------------------------------------------------------------------------
# Submit route
# ---------------------------------------------------------------------------

class TestSubmitRoute:

    _OWNER = 'test-user-id-123'

    @pytest.fixture
    def wired(self, monkeypatch):
        monkeypatch.setattr(dt_routes, '_get_submission', lambda db, sid: {
            'id': 5, 'user_id': self._OWNER, 'passage_id': 9, 'l1_language_id': 2})
        monkeypatch.setattr(dt_routes, '_cached_grade', lambda db, sid: None)
        monkeypatch.setattr(dt_routes, '_get_passage', lambda db, pid: {
            'id': 9, 'l2_text': 'gold', 'l2_language_id': 3, 'age_tier': 3, 'status': 'active'})
        monkeypatch.setattr(dt_routes, '_tokens_used_today', lambda db, uid: 0)
        persisted = []
        monkeypatch.setattr(dt_routes, '_persist_grade', lambda *a, **k: persisted.append(a))
        monkeypatch.setattr(dt_routes, '_persist_grading_assets', lambda *a, **k: None)
        monkeypatch.setattr(dt_routes, 'credit_study_time', lambda *a, **k: None)
        monkeypatch.setattr(dt_routes.repair_hooks, 'after_grade', lambda db, contract, **kw: contract)
        return persisted

    @staticmethod
    def _grader(*failures, answered=0, band=None):
        def _fake(db, **kwargs):
            for exc in failures:
                provider_errors.note_failure(exc, slug='m/x:free', role='primary')
            for _ in range(answered):
                provider_errors.note_answer(slug='m/y:free', role='fallback')
            return {
                'scores': {} if band is None else {'accuracy': band}, 'overall_band': band,
                'diff': [], 'errors': [], 'provisional': band is None,
                'grader_trace': {'tokens': {'in': 0, 'out': 0}},
            }
        return _fake

    @pytest.mark.parametrize('make', [key_limit, no_credits, bad_key, daily_quota])
    def test_refusal_returns_grading_unavailable_and_saves_nothing(
        self, client, auth_headers, monkeypatch, wired, caplog, make,
    ):
        monkeypatch.setattr(dt_routes, 'grade_submission', self._grader(make(), make()))
        with caplog.at_level(logging.ERROR, logger='routes.dual_translation'):
            resp = client.post('/api/dual-translation/5/submit', headers=auth_headers,
                               json={'reproduction': '猫です'})
        assert resp.status_code == 503
        body = json.loads(resp.data)
        assert body['error_code'] == 'GRADING_UNAVAILABLE' == provider_errors.ERROR_CODE
        assert 'not graded' in body['error']
        assert wired == []  # no dt_grade / dt_error_instance write
        records = [r for r in caplog.records if r.levelno == logging.ERROR
                   and 'DT grading unavailable' in r.getMessage()]
        assert len(records) == 1
        msg = records[0].getMessage()
        assert 'submission=5' in msg and 'm/x:free' in msg and str(make().status_code) in msg

    def test_transient_failure_keeps_the_provisional_path(self, client, auth_headers, monkeypatch, wired):
        monkeypatch.setattr(dt_routes, 'grade_submission', self._grader(timeout(), per_minute()))
        resp = client.post('/api/dual-translation/5/submit', headers=auth_headers,
                           json={'reproduction': '猫です'})
        assert resp.status_code == 200
        body = json.loads(resp.data)
        assert body['overall_band'] is None and body['provisional'] is True
        assert wired == []

    def test_refusal_then_a_real_grade_is_saved(self, client, auth_headers, monkeypatch, wired):
        monkeypatch.setattr(dt_routes, 'grade_submission', self._grader(key_limit(), answered=1, band=3))
        resp = client.post('/api/dual-translation/5/submit', headers=auth_headers,
                           json={'reproduction': '猫です'})
        assert resp.status_code == 200
        assert json.loads(resp.data)['overall_band'] == 3
        assert len(wired) == 1

    def test_tier0_grade_with_no_model_call_is_saved(self, client, auth_headers, monkeypatch, wired):
        monkeypatch.setattr(dt_routes, 'grade_submission', self._grader(band=4))
        resp = client.post('/api/dual-translation/5/submit', headers=auth_headers,
                           json={'reproduction': 'gold'})
        assert resp.status_code == 200
        assert len(wired) == 1


# ---------------------------------------------------------------------------
# Failed calls are stored (dt_grading_call), whether or not a grade is saved
# ---------------------------------------------------------------------------

class TestFailureRecords:
    """Every failed grading call keeps its provider error text, so a submit that
    stores no grade can be diagnosed from the database (2026-11-17: a submit
    whose two free models and paid fallback all failed left no trace but the
    host log)."""

    def test_recorder_keeps_every_failure_with_its_text(self):
        with provider_errors.capture() as calls:
            provider_errors.note_failure(key_limit(), slug='a', role='primary')
            provider_errors.note_failure(timeout(), slug='b', role='detector')
        assert [(f['slug'], f['role'], f['refused'], f['http_status']) for f in calls.failures] == [
            ('a', 'primary', True, 403), ('b', 'detector', False, None)]
        assert 'Key limit exceeded' in calls.failures[0]['error']
        assert calls.failures[0]['error'].startswith('PermissionDeniedError: ')
        assert calls.failures[1]['error'].startswith('APITimeoutError: ')

    def test_failure_text_is_capped_and_does_not_repeat_the_body(self):
        text = provider_errors.failure_text(key_limit())
        assert text.count('Key limit exceeded') == 1
        long = _status_error(openai.APIStatusError, 402, 'x' * 1000)
        assert len(provider_errors.failure_text(long)) == 300
        bare = RuntimeError('boom')
        assert provider_errors.failure_text(bare) == 'RuntimeError: boom'

    def test_body_not_in_message_is_appended(self):
        exc = _status_error(openai.APIStatusError, 402, 'short')
        exc.body = {'error': {'message': 'Insufficient credits'}}
        assert 'Insufficient credits' in provider_errors.failure_text(exc)

    def test_single_call_attempts_carry_the_provider_text(self, v6, monkeypatch):
        # Circuit breaker: only the primary attempt exists — its key-limit
        # refusal doomed the fallback and v2, which were not called.
        monkeypatch.setattr(scg, 'call_structured', _raise(key_limit))
        with provider_errors.capture() as calls:
            contract = _grade()
        assets = contract['grading_assets']
        assert [(a['role'], a['status']) for a in assets] == [
            ('primary', 'call_failed')]
        assert all('Key limit exceeded' in a['error'] for a in assets)
        assert [f['role'] for f in calls.failures] == ['primary']


class TestSubmitStoresFailedCalls:

    _OWNER = 'test-user-id-123'
    _ASSET = {'flow': 'single_call', 'role': 'primary', 'model_slug': 'm/x:free',
              'prompt_version': 'p', 'status': 'call_failed',
              'error': 'PermissionDeniedError: Key limit exceeded', 'tokens_in': 0,
              'tokens_out': 0, 'raw_truncated': False}

    @pytest.fixture
    def stored(self, monkeypatch):
        monkeypatch.setattr(DimensionService, 'get_language_code',
                            classmethod(lambda cls, lid: LANG_CODES.get(lid)))
        monkeypatch.setattr(dt_routes, '_get_submission', lambda db, sid: {
            'id': 5, 'user_id': self._OWNER, 'passage_id': 9, 'l1_language_id': 2})
        monkeypatch.setattr(dt_routes, '_cached_grade', lambda db, sid: None)
        monkeypatch.setattr(dt_routes, '_get_passage', lambda db, pid: {
            'id': 9, 'l2_text': 'gold', 'l2_language_id': 3, 'age_tier': 3, 'status': 'active'})
        monkeypatch.setattr(dt_routes, '_tokens_used_today', lambda db, uid: 0)
        out = {'grades': [], 'calls': []}
        monkeypatch.setattr(dt_routes, '_persist_grade', lambda *a, **k: out['grades'].append(a))
        monkeypatch.setattr(dt_routes, '_persist_grading_assets',
                            lambda db, sid, rows: out['calls'].append((sid, rows)))
        monkeypatch.setattr(dt_routes, 'credit_study_time', lambda *a, **k: None)
        monkeypatch.setattr(dt_routes.repair_hooks, 'after_grade', lambda db, contract, **kw: contract)
        return out

    def _grader(self, *, single_call_exc, band=None):
        asset = dict(self._ASSET)

        def _fake(db, **kwargs):
            provider_errors.note_failure(single_call_exc, slug='m/x:free', role='primary')
            return {
                'scores': {} if band is None else {'accuracy': band}, 'overall_band': band,
                'diff': [], 'errors': [], 'provisional': band is None,
                'grader_trace': {'tokens': {'in': 0, 'out': 0}, 'framework_version': 'single_call',
                                 'single_call': {'used': band is not None}},
                'grading_assets': [asset],
            }
        return _fake

    def _submit(self, client, auth_headers):
        return client.post('/api/dual-translation/5/submit', headers=auth_headers,
                           json={'reproduction': '猫です'})

    def test_refused_submit_stores_the_failed_call(self, client, auth_headers, monkeypatch, stored):
        monkeypatch.setattr(dt_routes, 'grade_submission', self._grader(single_call_exc=key_limit()))
        resp = self._submit(client, auth_headers)
        assert resp.status_code == 503
        assert stored['grades'] == []
        [(sid, rows)] = stored['calls']
        assert sid == 5
        assert len(rows) == 1  # stored once, from the grader's own asset record
        assert rows[0]['flow'] == 'single_call' and 'Key limit exceeded' in rows[0]['error']

    def test_no_grade_submit_stores_the_failed_call(self, client, auth_headers, monkeypatch, stored):
        monkeypatch.setattr(dt_routes, 'grade_submission', self._grader(single_call_exc=timeout()))
        resp = self._submit(client, auth_headers)
        assert resp.status_code == 200 and json.loads(resp.data)['provisional'] is True
        assert stored['grades'] == []
        [(_, rows)] = stored['calls']
        assert [r['flow'] for r in rows] == ['single_call']
        assert 'grading_assets' not in json.loads(resp.data)

    def test_graded_submit_stores_calls_once_after_the_grade(self, client, auth_headers, monkeypatch, stored):
        monkeypatch.setattr(dt_routes, 'grade_submission',
                            self._grader(single_call_exc=timeout(), band=3))
        resp = self._submit(client, auth_headers)
        assert resp.status_code == 200 and json.loads(resp.data)['overall_band'] == 3
        assert len(stored['grades']) == 1
        [(_, rows)] = stored['calls']
        assert [r['flow'] for r in rows] == ['single_call']
