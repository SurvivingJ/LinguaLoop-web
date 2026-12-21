"""Grading-provider refusals (investigation point 6).

When the grading provider refuses the call — OpenRouter 403 key limit, 402 no
credits, 401 bad key, 429 daily quota — every grader path used to swallow the
error and the submit route returned an empty provisional grade ("Grading didn't
finish", which invites a retry that can never succeed). Now:

* ``services.dual_translation.provider_errors`` classifies those errors and
  records, per grading request, what each model call did;
* every grader call site (single-call ``_attempt``, v2 ``_invoke_model``, v1
  ``_call_tier`` incl. its worker-thread Tier 2) reports into that record;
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
from services.dual_translation.router import ResolvedRoute
from tests.test_dual_translation_grader_cascade import (
    RUBRIC_CFG, TAXONOMY_CFG, _ten_word_gold, _ten_word_repro_five_wrong,
)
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
    monkeypatch.setattr(Config, 'DT_SINGLE_CALL_FREE_TRANSLATION', False)
    monkeypatch.setattr(Config, 'DT_SINGLE_CALL_EXPLAINER', False)
    monkeypatch.setattr(scg, '_log_call', lambda attempt, **kw: None)
    monkeypatch.setattr(
        grader_cascade, 'resolve_tier',
        lambda db, tier, lid, **k: ResolvedRoute(requested_tier=tier, used_tier=tier,
                                                 slug=f'{tier}/model', fell_open=False),
    )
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

    def test_single_call_then_v2_all_refused(self, v6, monkeypatch):
        # Circuit breaker: a key-limit refusal on the primary dooms the
        # fallback and the whole v2 flow (same OpenRouter key), so neither
        # is called. The outcome is the old all-refused one: no grade.
        monkeypatch.setattr(scg, 'call_structured', _raise(key_limit))
        monkeypatch.setattr(grader_cascade, 'call_model_with_usage', _raise(key_limit))
        with provider_errors.capture() as calls:
            contract = _grade(single_call=True, framework_v2=True)
        assert contract.get('overall_band') is None  # what used to reach the learner
        assert calls.refused_without_answer()
        roles = [r['role'] for r in calls.summary()]
        assert roles == ['primary']  # fallback and v2 were not called
        assert contract['grader_trace']['single_call']['path'] == 'circuit_breaker'

    def test_single_call_refused_but_v2_answers_is_not_unavailable(self, v6, monkeypatch):
        monkeypatch.setattr(scg, 'call_structured', _raise(daily_quota))
        monkeypatch.setattr(grader_cascade, 'call_model_with_usage',
                            lambda *a, **k: ('not json', 5, 5, 0.1))
        with provider_errors.capture() as calls:
            _grade(single_call=True, framework_v2=True)
        assert calls.refusals and calls.answered >= 1
        assert not calls.refused_without_answer()

    def test_single_call_transient_failure_is_not_a_refusal(self, v6, monkeypatch):
        monkeypatch.setattr(scg, 'call_structured', _raise(timeout))
        monkeypatch.setattr(grader_cascade, 'call_model_with_usage', _raise(server_error))
        with provider_errors.capture() as calls:
            _grade(single_call=True, framework_v2=True)
        assert calls.refusals == [] and calls.failed >= 3
        assert not calls.refused_without_answer()

    def test_v1_concurrent_tier2_records_from_its_worker_thread(self, monkeypatch):
        monkeypatch.setattr(DimensionService, 'get_language_code', classmethod(lambda cls, lid: LANG_CODES.get(lid)))
        monkeypatch.setattr(grader_cascade, 'get_active_rubric', lambda db: RUBRIC_CFG)
        monkeypatch.setattr(grader_cascade, 'get_active_taxonomy', lambda db: TAXONOMY_CFG)
        monkeypatch.setattr(
            grader_cascade, 'resolve_tier',
            lambda db, tier, lid, **k: ResolvedRoute(requested_tier=tier, used_tier=tier,
                                                     slug=f'{tier}-slug', fell_open=False),
        )
        threads = set()

        def _refuse(model, *a, **k):
            threads.add(threading.get_ident())
            raise no_credits()
        monkeypatch.setattr(grader_cascade, 'call_model_with_usage', _refuse)
        tier0.clear_cache()
        with provider_errors.capture() as calls:
            grader_cascade.grade_submission(
                None, passage_id=643, gold_l2=_ten_word_gold(),
                reproduction=_ten_word_repro_five_wrong(),
                l2_language_id=2, l1_language_id=1, age_tier=3, framework_v2=False, single_call=False,
            )
        tier0.clear_cache()
        assert len(threads) == 2  # tier 1 on this thread, tier 2 on the worker
        assert sorted(r['role'] for r in calls.summary()) == ['tier1', 'tier2']
        assert calls.refused_without_answer()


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

    def _counting(self, monkeypatch, single_exc, flow_exc=None):
        counts = {'single': [], 'flow': []}

        def _single(slug, *a, **k):
            counts['single'].append(slug)
            raise single_exc()

        def _flow(slug, *a, **k):
            counts['flow'].append(slug)
            raise (flow_exc or single_exc)()

        monkeypatch.setattr(scg, 'call_structured', _single)
        monkeypatch.setattr(grader_cascade, 'call_model_with_usage', _flow)
        return counts

    def test_auth_refusal_calls_nothing_else(self, v6, monkeypatch):
        counts = self._counting(monkeypatch, bad_key)
        with provider_errors.capture() as calls:
            contract = _grade(single_call=True, framework_v2=True)
        assert counts == {'single': ['primary/model:free'], 'flow': []}
        assert contract['overall_band'] is None and contract['provisional'] is True
        assert calls.refused_without_answer()

    def test_no_credits_with_paid_models_left_calls_nothing_else(self, v6, monkeypatch):
        monkeypatch.setattr(Config, 'DT_SINGLE_CALL_MODEL', 'primary/model')
        monkeypatch.setattr(Config, 'DT_SINGLE_CALL_FALLBACK_MODEL', 'fallback/model')
        counts = self._counting(monkeypatch, no_credits)
        contract = _grade(single_call=True, framework_v2=True)
        assert counts == {'single': ['primary/model'], 'flow': []}
        assert contract['overall_band'] is None

    def test_no_credits_still_tries_a_free_fallback(self, v6, monkeypatch):
        # Fixture slugs are :free: the fallback still gets its turn — a
        # free model needs no credits. (It refuses here too, and then the
        # paid v2 models are doomed by the credits refusal and skipped.)
        counts = self._counting(monkeypatch, no_credits)
        _grade(single_call=True, framework_v2=True)
        assert counts['single'] == ['primary/model:free', 'fallback/model:free']
        assert counts['flow'] == []

    def test_free_quota_skips_free_fallback_but_tries_paid_v2(self, v6, monkeypatch):
        counts = self._counting(monkeypatch, daily_quota)
        monkeypatch.setattr(grader_cascade, 'call_model_with_usage',
                            lambda slug, *a, **k: counts['flow'].append(slug) or ('not json', 5, 5, 0.1))
        with provider_errors.capture() as calls:
            _grade(single_call=True, framework_v2=True)
        assert counts['single'] == ['primary/model:free']  # free fallback doomed too
        assert counts['flow'] == ['tier1/model', 'tier2/model']  # paid v2 is the way out
        assert not calls.refused_without_answer()

    @pytest.mark.parametrize('make', [_generic_quota, _model_forbidden, timeout, per_minute])
    def test_ambiguous_and_ordinary_failures_fall_through(self, v6, monkeypatch, make):
        counts = self._counting(monkeypatch, make)
        _grade(single_call=True, framework_v2=True)
        assert counts['single'] == ['primary/model:free', 'fallback/model:free']
        assert counts['flow'] == ['tier1/model', 'tier2/model']

    def test_v2_detector_refusal_skips_verifier(self, v6, monkeypatch):
        counts = self._counting(monkeypatch, bad_key)
        contract = _grade(single_call=False, framework_v2=True)
        assert counts['flow'] == ['tier1/model']  # verifier not called
        assert contract['overall_band'] is None and contract['provisional'] is True
        assert 'verifier not called' in contract['grader_trace']['reason']

    def test_v2_detector_ordinary_failure_still_calls_verifier(self, v6, monkeypatch):
        counts = self._counting(monkeypatch, timeout)
        _grade(single_call=False, framework_v2=True)
        assert counts['flow'] == ['tier1/model', 'tier2/model']

    def test_v1_tier1_refusal_skips_sequential_tier2(self, v6, monkeypatch):
        counts = self._counting(monkeypatch, bad_key)
        contract = _grade(single_call=False, framework_v2=False)
        assert counts['flow'] == ['tier1/model']  # tier2 not called
        # v1 both-fail semantics preserved: fail-open scores, route discards
        # the contract on refused_without_answer.
        assert contract['overall_band'] is not None
        assert contract['grader_trace']['fell_open'] is True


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
        monkeypatch.setattr(grader_cascade, 'call_model_with_usage', _raise(key_limit))
        with provider_errors.capture() as calls:
            contract = _grade(single_call=True, framework_v2=True)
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

    def _grader(self, *, single_call_exc, flow_exc=None, band=None, framework_version=2):
        asset = dict(self._ASSET)

        def _fake(db, **kwargs):
            provider_errors.note_failure(single_call_exc, slug='m/x:free', role='primary')
            if flow_exc is not None:
                provider_errors.note_failure(flow_exc, slug='tier1/model', role='detector')
            return {
                'scores': {} if band is None else {'accuracy': band}, 'overall_band': band,
                'diff': [], 'errors': [], 'provisional': band is None,
                'grader_trace': {'tokens': {'in': 0, 'out': 0}, 'framework_version': framework_version,
                                 'single_call': {'used': False}},
                'grading_assets': [asset],
            }
        return _fake

    def _submit(self, client, auth_headers):
        return client.post('/api/dual-translation/5/submit', headers=auth_headers,
                           json={'reproduction': '猫です'})

    def test_refused_submit_stores_every_failed_call(self, client, auth_headers, monkeypatch, stored):
        monkeypatch.setattr(dt_routes, 'grade_submission',
                            self._grader(single_call_exc=key_limit(), flow_exc=no_credits()))
        resp = self._submit(client, auth_headers)
        assert resp.status_code == 503
        assert stored['grades'] == []
        [(sid, rows)] = stored['calls']
        assert sid == 5
        assert rows[0]['flow'] == 'single_call' and 'Key limit exceeded' in rows[0]['error']
        flow_row = rows[1]
        assert {k: flow_row[k] for k in ('flow', 'role', 'model_slug', 'prompt_version',
                                         'prompt_variant', 'l2_code', 'status')} == {
            'flow': 'v2', 'role': 'fallback', 'model_slug': 'tier1/model',
            'prompt_version': 'configured-flow', 'prompt_variant': 'detector',
            'l2_code': 'ja', 'status': 'call_failed'}
        assert 'Insufficient credits' in flow_row['error']
        assert len(rows) == 2  # the single-call failure is not stored twice

    def test_provisional_submit_stores_the_failed_calls(self, client, auth_headers, monkeypatch, stored):
        monkeypatch.setattr(dt_routes, 'grade_submission',
                            self._grader(single_call_exc=timeout(), flow_exc=server_error()))
        resp = self._submit(client, auth_headers)
        assert resp.status_code == 200 and json.loads(resp.data)['provisional'] is True
        assert stored['grades'] == []
        [(_, rows)] = stored['calls']
        assert [r['flow'] for r in rows] == ['single_call', 'v2']
        assert rows[1]['error'].startswith('InternalServerError: ')
        assert 'grading_assets' not in json.loads(resp.data)

    def test_graded_submit_stores_calls_once_after_the_grade(self, client, auth_headers, monkeypatch, stored):
        monkeypatch.setattr(dt_routes, 'grade_submission',
                            self._grader(single_call_exc=timeout(), flow_exc=timeout(), band=3,
                                         framework_version=1))
        resp = self._submit(client, auth_headers)
        assert resp.status_code == 200 and json.loads(resp.data)['overall_band'] == 3
        assert len(stored['grades']) == 1
        [(_, rows)] = stored['calls']
        assert [r['flow'] for r in rows] == ['single_call', 'v1']
