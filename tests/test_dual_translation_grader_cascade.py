"""Unit tests for the dual-translation grading cascade orchestrator (TASK-606).

DB-free and OpenRouter-free: every test mocks the cascade's boundaries —
``get_active_rubric``, ``get_active_taxonomy``, ``resolve_tier``, and
``call_model_with_usage`` — exactly like test_dual_translation_router.py mocks
``get_template_config``/``fetch_model_list``. Nothing here touches Supabase or
OpenRouter. ``DimensionService.get_language_code`` is also mocked since it
otherwise needs a populated class-level cache this test process never loads.
"""

import json
import pytest

from services.dimension_service import DimensionService
from services.dual_translation import grader_cascade, prompts, tier0
from services.dual_translation.router import ResolvedRoute


# ---------------------------------------------------------------------------
# Fixtures / fakes
# ---------------------------------------------------------------------------

LANG_CODES = {1: 'zh', 2: 'en', 3: 'ja'}

RUBRIC_CFG = {
    'weights': {
        'default': {
            'accuracy': 0.3, 'understandability': 0.3,
            'fidelity': 0.15, 'range': 0.15, 'naturalness': 0.1,
        },
    },
}

TAXONOMY_CFG = {
    'pairs': {'en': {'subtypes': ['article_omission', 'preposition']}},
    'templates': {'article_omission': {'zh': '你写的是{learner_form}，应改为{corrected_form}。'}},
}


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    monkeypatch.setattr(DimensionService, 'get_language_code', classmethod(lambda cls, lid: LANG_CODES.get(lid)))
    tier0.clear_cache()
    yield
    tier0.clear_cache()


def _route(tier, slug):
    return ResolvedRoute(requested_tier=tier, used_tier=tier if slug else 'tier0', slug=slug, fell_open=slug is None)


def _ten_word_gold():
    return ' '.join(f'word{i}' for i in range(10))


def _ten_word_repro_one_wrong():
    tokens = [f'word{i}' for i in range(10)]
    tokens[9] = 'totallydifferent'
    return ' '.join(tokens)







def _make_call_model(responses: dict, captured: list = None):
    """responses: {model_slug: parsed_dict_or_raw_string}."""
    def _fake(model, prompt, *, system_prompt=None, temperature=0.0, **kwargs):
        if captured is not None:
            captured.append({'model': model, 'prompt': prompt, 'system_prompt': system_prompt})
        if model not in responses:
            raise AssertionError(f'unexpected model called: {model!r}')
        payload = responses[model]
        content = payload if isinstance(payload, str) else json.dumps(payload)
        return content, 10, 5, 0.05
    return _fake


# ---------------------------------------------------------------------------
# Tier 0 short-circuit
# ---------------------------------------------------------------------------

def test_grade_submission_tier0_resolved_short_circuits_no_model_call(monkeypatch):
    def _boom(*a, **k):
        raise AssertionError('should not be called when Tier 0 resolves')

    monkeypatch.setattr(grader_cascade, 'get_active_rubric', _boom)
    monkeypatch.setattr(grader_cascade, 'get_active_taxonomy', _boom)
    monkeypatch.setattr(grader_cascade, 'resolve_tier', _boom)
    monkeypatch.setattr(grader_cascade, 'call_model_with_usage', _boom)

    gold = 'The quick brown fox jumps over the lazy dog'
    result = grader_cascade.grade_submission(
        db=None, passage_id=1, gold_l2=gold, reproduction=gold,
        l2_language_id=2, l1_language_id=1, age_tier=3,
    )

    assert result['scores'] == {dim: 4 for dim in tier0.RUBRIC_DIMENSIONS}
    assert result['overall_band'] == 4
    assert result['errors'] == []
    assert result['grader_trace']['tier'] == 'tier0'
    assert result['grader_trace']['deterministic_prefilter'] is True


# ---------------------------------------------------------------------------
# render_explanation
# ---------------------------------------------------------------------------

def test_render_explanation_uses_template_when_present():
    text, used_fallback = grader_cascade.render_explanation(
        TAXONOMY_CFG, 'article_omission', 'zh', learner_form='foo', corrected_form='foobar',
    )
    assert used_fallback is False
    assert 'foo' in text and 'foobar' in text


def test_render_explanation_falls_back_when_template_missing():
    text, used_fallback = grader_cascade.render_explanation(
        TAXONOMY_CFG, 'preposition', 'zh', learner_form='foo', corrected_form='foobar',
    )
    assert used_fallback is True
    assert text  # never blank
    assert 'foobar' in text


def test_render_explanation_addition_with_empty_correction_omits_correction():
    """TASK-638: addition errors have a zero-width reference span, so the generic
    fallback must not quote an empty corrected_form."""
    text, used_fallback = grader_cascade.render_explanation(
        TAXONOMY_CFG, 'preposition', 'zh', learner_form='foo', corrected_form='',
    )
    assert used_fallback is True
    assert 'corrected:' not in text
    assert 'foo' in text


def test_render_explanation_falls_back_when_template_quotes_absent_correction():
    """A subtype template referencing {corrected_form} must not render an empty
    quotation when the correction is legitimately absent."""
    text, used_fallback = grader_cascade.render_explanation(
        TAXONOMY_CFG, 'article_omission', 'zh', learner_form='foo', corrected_form='',
    )
    assert used_fallback is True
    assert 'foo' in text


# ---------------------------------------------------------------------------
# compute_overall_band
# ---------------------------------------------------------------------------

def test_compute_overall_band_weighted_mean():
    scores = {'accuracy': 3, 'understandability': 4, 'fidelity': 3, 'range': 3, 'naturalness': 2}
    band = grader_cascade.compute_overall_band(scores, RUBRIC_CFG, 'en')
    assert band == 3


def test_compute_overall_band_falls_back_to_equal_weights_when_unconfigured():
    scores = {dim: 4 for dim in tier0.RUBRIC_DIMENSIONS}
    band = grader_cascade.compute_overall_band(scores, {}, 'en')
    assert band == 4


# ---------------------------------------------------------------------------
# TASK-624: tier-0 diff -> candidate regions
# ---------------------------------------------------------------------------

def test_diff_regions_filters_equal_and_maps_fields():
    diff = [
        {'op': 'equal', 'correct': 'word0', 'user': 'word0', 'is_correct': True},
        {'op': 'replace', 'correct': 'word9', 'user': 'totallydifferent', 'is_correct': False},
        {'op': 'delete', 'correct': 'gone', 'user': None, 'is_correct': False},
        {'op': 'insert', 'correct': None, 'user': 'extra', 'is_correct': False},
    ]
    regions = grader_cascade._diff_regions(diff)
    assert regions == [
        {'op': 'replace', 'ref': 'word9', 'repro': 'totallydifferent'},
        {'op': 'delete', 'ref': 'gone', 'repro': ''},
        {'op': 'insert', 'ref': '', 'repro': 'extra'},
    ]


def test_diff_regions_caps_at_20():
    diff = [{'op': 'replace', 'correct': f'c{i}', 'user': f'u{i}', 'is_correct': False} for i in range(50)]
    regions = grader_cascade._diff_regions(diff)
    assert len(regions) == grader_cascade.DIFF_REGION_CAP == 20




# ---------------------------------------------------------------------------
# TASK-624: _decode_error substring repair (before dropping)
# ---------------------------------------------------------------------------

def _base_raw(**overrides):
    raw = {
        'span_repro': [0, 1], 'span_ref': [0, 1],
        'category': 0, 'source': 0, 'severity': 0, 'subtype': 0,
        'learner_form': 'x', 'corrected_form': 'y',
        'confidence': 0.8, 'is_mistake': False,
    }
    raw.update(overrides)
    return raw


def test_decode_error_repairs_off_by_one_span_by_substring_search():
    reproduction = 'the quick brown fox'   # 'quick' is [4,9]
    reference = 'the rapid brown fox'       # 'rapid' is [4,9]
    raw = _base_raw(
        span_repro=[3, 8],           # off by one — text[3:8] == ' quic', not 'quick'
        learner_form='quick',
        span_ref=[4, 9], corrected_form='rapid',
    )
    decoded = grader_cascade._decode_error(raw, ['article_omission', 'preposition'], TAXONOMY_CFG, 'zh', reproduction, reference)
    assert decoded is not None
    assert decoded['span_reproduction'] == [4, 9]   # repaired
    assert decoded['learner_form'] == 'quick'


def test_decode_error_keeps_omission_with_empty_learner_form():
    # The baseline dropped a real omission (empty learner_form at a zero-width
    # span). It must now be kept: the corrected_form carries the omitted text.
    reproduction = 'abcdefghij'              # len 10; [7,7] is an in-bounds omission point
    reference = 'XYabcdefghij'               # 'XY' is [0,2]
    raw = _base_raw(
        span_repro=[7, 7], learner_form='',
        span_ref=[0, 2], corrected_form='XY',
    )
    decoded = grader_cascade._decode_error(raw, ['article_omission', 'preposition'], TAXONOMY_CFG, 'zh', reproduction, reference)
    assert decoded is not None
    assert decoded['span_reproduction'] == [7, 7]
    assert decoded['learner_form'] == ''
    assert decoded['corrected_form'] == 'XY'


def test_decode_error_drops_form_that_is_nowhere_in_text():
    reproduction = 'hello world'
    reference = 'hello there'
    raw = _base_raw(
        span_repro=[0, 3], learner_form='zzz',   # 'zzz' not in reproduction at all
        span_ref=[0, 3], corrected_form='hel',
    )
    decoded = grader_cascade._decode_error(raw, ['article_omission', 'preposition'], TAXONOMY_CFG, 'zh', reproduction, reference)
    assert decoded is None


# ---------------------------------------------------------------------------
# TASK-625: severity triad decode (range check widens via len(SEVERITY_ENUM))
# ---------------------------------------------------------------------------

def test_decode_error_severity_index_2_is_critical():
    # The third triad level must decode — TASK-624's 2-level enum had no index 2.
    reproduction = 'hello world'
    reference = 'goodbye world'
    raw = _base_raw(
        severity=2,
        span_repro=[0, 5], learner_form='hello',
        span_ref=[0, 7], corrected_form='goodbye',
    )
    decoded = grader_cascade._decode_error(raw, ['article_omission', 'preposition'], TAXONOMY_CFG, 'zh', reproduction, reference)
    assert decoded is not None
    assert decoded['severity'] == 'critical'


def test_decode_error_drops_out_of_range_severity_index():
    # Index 3 is past the triad — the enum-length range check must reject it.
    reproduction = 'hello world'
    reference = 'goodbye world'
    raw = _base_raw(
        severity=3,
        span_repro=[0, 5], learner_form='hello',
        span_ref=[0, 7], corrected_form='goodbye',
    )
    decoded = grader_cascade._decode_error(raw, ['article_omission', 'preposition'], TAXONOMY_CFG, 'zh', reproduction, reference)
    assert decoded is None


# ---------------------------------------------------------------------------
# TASK-634: nearest-occurrence snapping, normalization fallback, raw-text regions
# ---------------------------------------------------------------------------

def test_decode_error_repeated_token_off_by_one_snaps_to_nearest_occurrence():
    # 'the' occurs twice; the error is on the SECOND one ([12,15]). An off-by-one
    # span must relocate to the occurrence NEAREST the model's span, not the first
    # (TASK-634 (1) — text.find would teleport the highlight to the wrong 'the').
    reproduction = 'the cat saw the dog'   # 2nd 'the' is [12,15]
    reference = 'the cat saw the dog'
    raw = _base_raw(
        span_repro=[13, 16], learner_form='the',   # off by one, near the 2nd 'the'
        span_ref=[12, 15], corrected_form='the',
    )
    decoded = grader_cascade._decode_error(
        raw, ['article_omission', 'preposition'], TAXONOMY_CFG, 'zh', reproduction, reference, 'en',
    )
    assert decoded is not None
    assert decoded['span_reproduction'] == [12, 15]   # nearest, not [0, 3]
    assert decoded['learner_form'] == 'the'


def test_decode_error_first_occurrence_when_span_anchors_there():
    # Same repeated token, but the model's span sits by the FIRST 'the' ([0,3]);
    # an off-by-one there must stay on the first, proving it's genuinely nearest-
    # anchored and not just always snapping to the last occurrence.
    reproduction = 'the cat saw the dog'
    reference = 'the cat saw the dog'
    raw = _base_raw(
        span_repro=[1, 4], learner_form='the',      # off by one, near the 1st 'the'
        span_ref=[0, 3], corrected_form='the',
    )
    decoded = grader_cascade._decode_error(
        raw, ['article_omission', 'preposition'], TAXONOMY_CFG, 'zh', reproduction, reference, 'en',
    )
    assert decoded is not None
    assert decoded['span_reproduction'] == [0, 3]


def test_decode_error_resolves_fullwidth_halfwidth_katakana_via_folding():
    # JA: the learner text carries half-width katakana ｶﾒﾗ; the model echoed the
    # full-width form カメラ, so no exact substring exists. A normalization-aware
    # fallback (NFKC + kata2hira) must resolve it and map back to the raw half-width
    # span — instead of silently dropping a real error (TASK-634 (2)).
    reproduction = 'これはｶﾒﾗです'     # half-width katakana ｶﾒﾗ at [3,6]
    reference = 'これはカメラです'       # full-width katakana カメラ at [3,6]
    raw = _base_raw(
        span_repro=[3, 6], learner_form='カメラ',    # full-width echo — not a literal substring
        span_ref=[3, 6], corrected_form='カメラ',
    )
    decoded = grader_cascade._decode_error(
        raw, ['article_omission', 'preposition'], TAXONOMY_CFG, 'zh', reproduction, reference, 'ja',
    )
    assert decoded is not None
    assert decoded['span_reproduction'] == [3, 6]
    assert decoded['learner_form'] == 'ｶﾒﾗ'          # remapped to the raw half-width substring


def test_decode_error_resolves_capitalized_en_token_via_casefold():
    # EN: the learner wrote 'The' (sentence-initial); the model reported the form
    # lower-cased as 'the'. Casefold folding must resolve it and remap the form to
    # the raw capitalised substring (TASK-634 (2)).
    reproduction = 'The dog barks'      # 'The' at [0,3]
    reference = 'The dog barks'
    raw = _base_raw(
        span_repro=[0, 3], learner_form='the',       # lower-cased echo of 'The'
        span_ref=[0, 3], corrected_form='The',
    )
    decoded = grader_cascade._decode_error(
        raw, ['article_omission', 'preposition'], TAXONOMY_CFG, 'zh', reproduction, reference, 'en',
    )
    assert decoded is not None
    assert decoded['span_reproduction'] == [0, 3]
    assert decoded['learner_form'] == 'The'           # raw substring, not the lower-cased echo


def test_decode_error_drops_form_absent_even_under_folding():
    # A form that isn't in the text even after folding is still unrepairable.
    reproduction = 'The dog barks'
    reference = 'The dog barks'
    raw = _base_raw(
        span_repro=[0, 3], learner_form='ZZZ',
        span_ref=[0, 3], corrected_form='The',
    )
    decoded = grader_cascade._decode_error(
        raw, ['article_omission', 'preposition'], TAXONOMY_CFG, 'zh', reproduction, reference, 'en',
    )
    assert decoded is None


def test_diff_regions_emits_raw_substrings_not_normalized_tokens():
    # The tier-0 diff carries doubly-normalized tokens ('fox'/'dog'); the region
    # hints must be the RAW substrings ('Fox'/'Dog') as they appear in the raw
    # gold/reproduction, so the model quotes forms it can verify (TASK-634 (3)).
    gold = 'The Fox.'
    repro = 'The Dog.'
    diff = [{'op': 'replace', 'correct': 'fox', 'user': 'dog', 'is_correct': False}]
    regions = grader_cascade._diff_regions(diff, gold, repro, 'en')
    assert regions == [{'op': 'replace', 'ref': 'Fox', 'repro': 'Dog'}]


def test_diff_regions_repeated_token_maps_successive_occurrences():
    # A token that appears twice in the diff resolves to successive raw occurrences
    # via the per-side cursor, not the same first occurrence both times.
    gold = 'Go now, go now.'
    repro = 'x'
    diff = [
        {'op': 'replace', 'correct': 'go', 'user': 'a', 'is_correct': False},
        {'op': 'replace', 'correct': 'go', 'user': 'b', 'is_correct': False},
    ]
    regions = grader_cascade._diff_regions(diff, gold, repro, 'en')
    # First 'go' -> 'Go' at [0,2]; second 'go' -> the lower-case 'go' at [8,10].
    assert regions[0]['ref'] == 'Go'
    assert regions[1]['ref'] == 'go'


# ===========================================================================
# TASK-628 — Evidence-First Grading v2 (Detector / Verifier cascade).
#
# The rubric fixture carries the TASK-627 v5 scoring keys the
# derived-scoring module requires; the taxonomy fixture carries subtype_meta.
# ===========================================================================

# Rubric v5 shape: weights + the three derived-scoring keys (approved provisional
# defaults from the tech spec §4 / TASK-627 seed).
RUBRIC_CFG_V5 = {
    'weights': {
        'default': {
            'accuracy': 0.3, 'understandability': 0.3,
            'fidelity': 0.15, 'range': 0.15, 'naturalness': 0.1,
        },
    },
    'severity_weights': {'minor': 1, 'major': 5, 'critical': 25},
    'understandability_weights': {'minor': 0, 'major': 2, 'critical': 25},
    'band_thresholds': {
        'accuracy': [1, 6, 15], 'fidelity': [1, 6, 15], 'understandability': [2, 6, 25],
    },
}

# subtype index 0 = word_choice (fidelity), index 1 = tense_aspect (accuracy).
TAXONOMY_CFG_V5 = {
    'pairs': {'en': {'subtypes': ['word_choice', 'tense_aspect']}},
    'subtype_meta': {
        'word_choice': {'dimension': 'fidelity'},
        'tense_aspect': {'dimension': 'accuracy'},
    },
    'templates': {
        'word_choice': {'zh': '用词：{learner_form} → {corrected_form}。'},
        'tense_aspect': {'zh': '时态：{learner_form} → {corrected_form}。'},
    },
}

# One detector error: word_choice (fidelity) / major, at the real word9 diff.
DETECTOR_OK = {
    'confidence': 0.9,
    'errors': [{
        'span_repro': [54, 70], 'span_ref': [54, 59],
        'category': 1, 'source': 0, 'severity': 1, 'subtype': 0,
        'learner_form': 'totallydifferent', 'corrected_form': 'word9',
        'confidence': 0.8, 'is_mistake': False,
    }],
    'highlights': [{'span_repro': [0, 5], 'reason': 0}],
}

VERIFIER_OK = {
    'confidence': 0.9,
    'verdicts': [{'error_index': 0, 'verdict': 0}],
    'added_errors': [],
    'judgments': {
        'naturalness': {'band': 3, 'evidence_spans': [[0, 5]]},
        'range': {'band': 3, 'evidence_spans': [[6, 11]]},
    },
}

_ADDED_ERROR = {
    'span_repro': [54, 70], 'span_ref': [54, 59],
    'category': 1, 'source': 0, 'severity': 1, 'subtype': 0,
    'learner_form': 'totallydifferent', 'corrected_form': 'word9',
    'confidence': 0.8, 'is_mistake': False,
}


def _v2_setup(monkeypatch, responses, captured=None):
    monkeypatch.setattr(grader_cascade, 'get_active_rubric', lambda db: RUBRIC_CFG_V5)
    monkeypatch.setattr(grader_cascade, 'get_active_taxonomy', lambda db: TAXONOMY_CFG_V5)
    monkeypatch.setattr(grader_cascade, 'get_active_rubric_version', lambda db: 5)
    monkeypatch.setattr(grader_cascade, 'get_active_taxonomy_version', lambda db: 5)
    monkeypatch.setattr(grader_cascade, 'resolve_tier', lambda db, tier, lid, **k: _route(tier, f'{tier}-slug'))
    monkeypatch.setattr(grader_cascade, 'call_model_with_usage', _make_call_model(responses, captured=captured))


def _run_v2(monkeypatch, responses, *, gold=None, repro=None, captured=None):
    _v2_setup(monkeypatch, responses, captured=captured)
    return grader_cascade.grade_submission(
        db=None, passage_id=99, gold_l2=gold or _ten_word_gold(),
        reproduction=repro or _ten_word_repro_one_wrong(),
        l2_language_id=2, l1_language_id=1, age_tier=3,
    )


# ---------------------------------------------------------------------------
# Happy path: detector + verifier -> derived scoring
# ---------------------------------------------------------------------------

def test_v2_happy_path_detector_verifier_derived_scoring(monkeypatch):
    result = _run_v2(monkeypatch, {'tier1-slug': DETECTOR_OK, 'tier2-slug': VERIFIER_OK})

    # Derived: fidelity penalty 5 (one major word_choice) -> band 3; accuracy 0 ->
    # 4; understandability 2 -> 4. Judged naturalness/range 3.
    assert result['scores'] == {
        'accuracy': 4, 'fidelity': 3, 'understandability': 4, 'naturalness': 3, 'range': 3,
    }
    assert result['overall_band'] == 4  # weighted mean 3.6 -> 4
    assert result['provisional'] is False

    assert len(result['errors']) == 1
    err = result['errors'][0]
    assert err['subtype'] == 'word_choice'
    assert err['severity'] == 'major'
    assert err['explanation'] == '用词：totallydifferent → word9。'

    assert result['highlights'] == [{'span_reproduction': [0, 5], 'reason': 'grammar'}]

    trace = result['grader_trace']
    assert trace['framework_version'] == 2
    assert trace['provisional'] is False
    assert trace['rejected_count'] == 0
    assert trace['prompt_version'] == {'rubric': 5, 'taxonomy': 5}
    assert trace['tier'] == 'tier2'


def test_v2_max_tier_tier1_skips_verifier(monkeypatch):
    # Budget-gate hook (retargeted from the deleted v1 test): max_tier='tier1'
    # runs the Detector only; grade is provisional, judged dims absent.
    captured = []
    _v2_setup(monkeypatch, {'tier1-slug': DETECTOR_OK}, captured=captured)
    result = grader_cascade.grade_submission(
        db=None, passage_id=99, gold_l2=_ten_word_gold(),
        reproduction=_ten_word_repro_one_wrong(),
        l2_language_id=2, l1_language_id=1, age_tier=3, max_tier='tier1',
    )
    assert [c['model'] for c in captured] == ['tier1-slug']
    assert result['provisional'] is True
    assert 'naturalness' not in result['scores']
    assert result['grader_trace']['tier'] == 'tier1'


def test_v2_detector_prompt_carries_candidate_regions(monkeypatch):
    # Retargeted from the deleted v1 tier-calls test: tier-0 candidate regions
    # surface in the Detector user prompt.
    captured = []
    _run_v2(monkeypatch, {'tier1-slug': DETECTOR_OK, 'tier2-slug': VERIFIER_OK},
            captured=captured)
    detector = [c for c in captured if c['model'] == 'tier1-slug']
    assert detector and 'CANDIDATE REGIONS' in detector[0]['prompt']
    assert 'totallydifferent' in detector[0]['prompt']


# ---------------------------------------------------------------------------
# TASK-842: taxonomy_version stamping
# ---------------------------------------------------------------------------

def test_v2_stamps_taxonomy_version_on_every_final_error(monkeypatch):
    _v2_setup(monkeypatch, {'tier1-slug': DETECTOR_OK, 'tier2-slug': VERIFIER_OK})
    monkeypatch.setattr(grader_cascade, 'get_active_taxonomy_version', lambda db: 6)
    result = grader_cascade.grade_submission(
        db=None, passage_id=99, gold_l2=_ten_word_gold(),
        reproduction=_ten_word_repro_one_wrong(),
        l2_language_id=2, l1_language_id=1, age_tier=3,
    )

    assert result['errors']
    assert [e['taxonomy_version'] for e in result['errors']] == [6] * len(result['errors'])
    # Same value the trace reports — one source of truth per grade.
    assert result['grader_trace']['prompt_version']['taxonomy'] == 6


# ---------------------------------------------------------------------------
# TASK-845: word_choice explanation_variant (v6-gated)
# ---------------------------------------------------------------------------

# v6 marker = meaning_inversion in the resolved list (same gate as TASK-843).
TAXONOMY_CFG_V6 = {
    **TAXONOMY_CFG_V5,
    'pairs': {'en': {'subtypes': ['word_choice', 'tense_aspect', 'meaning_inversion']}},
    'subtype_meta': {**TAXONOMY_CFG_V5['subtype_meta'], 'meaning_inversion': {'dimension': 'fidelity'}},
}


def _run_v6(monkeypatch, responses, *, resolver=None, explainer_seen=None):
    _v2_setup(monkeypatch, responses)
    monkeypatch.setattr(grader_cascade, 'get_active_taxonomy', lambda db: TAXONOMY_CFG_V6)
    if resolver is not None:
        monkeypatch.setattr(grader_cascade.word_choice_variant, 'resolve_variants', resolver)
    if explainer_seen is not None:
        def _fake_explainer(db, *, errors, **kw):
            explainer_seen.extend(dict(e) for e in errors)
            return errors, 0, 0, None
        monkeypatch.setattr(grader_cascade.explainer, 'attach_explanations', _fake_explainer)
    return grader_cascade.grade_submission(
        db=None, passage_id=99, gold_l2=_ten_word_gold(),
        reproduction=_ten_word_repro_one_wrong(),
        l2_language_id=2, l1_language_id=1, age_tier=3,
    )


def test_v5_has_no_variant_key_trace_or_resolver_call(monkeypatch):
    def _boom(*a, **k):
        raise AssertionError('resolver must not run under v5')
    monkeypatch.setattr(grader_cascade.word_choice_variant, 'resolve_variants', _boom)
    result = _run_v2(monkeypatch, {'tier1-slug': DETECTOR_OK, 'tier2-slug': VERIFIER_OK})

    assert result['errors']
    assert all('explanation_variant' not in e for e in result['errors'])
    assert 'variant_basis' not in result['grader_trace']


def test_v6_decodes_model_variant_and_resolves_before_explainer(monkeypatch):
    calls, seen = [], []

    def _resolver(db, errors, *, l2_code, l2_language_id, l1_language_id):
        calls.append(([e.get('explanation_variant') for e in errors], l2_code, l2_language_id, l1_language_id))
        for e in errors:
            e['explanation_variant'] = 'false_synonym' if e['subtype'] == 'word_choice' else None
        return {'same_lemma': 0, 'shared_gloss': 1, 'model': 0, 'default': 0}

    detector = {**DETECTOR_OK, 'errors': [{**DETECTOR_OK['errors'][0], 'explanation_variant': 2}]}
    result = _run_v6(monkeypatch, {'tier1-slug': detector, 'tier2-slug': VERIFIER_OK},
                     resolver=_resolver, explainer_seen=seen)

    # Model's index 2 decoded to its slug and handed to the resolver as the model call.
    assert calls == [(['false_synonym'], 'en', 2, 1)]
    # The explainer already sees the resolved variant (post-pass runs before it).
    assert [e['explanation_variant'] for e in seen] == ['false_synonym']
    assert result['errors'][0]['explanation_variant'] == 'false_synonym'
    assert result['grader_trace']['variant_basis'] == {
        'same_lemma': 0, 'shared_gloss': 1, 'model': 0, 'default': 0}


@pytest.mark.parametrize('raw_variant', [7, -1, 'false_synonym', None])
def test_v6_invalid_model_variant_is_none_and_never_drops_the_error(monkeypatch, raw_variant):
    calls = []

    def _resolver(db, errors, **kw):
        calls.append([e.get('explanation_variant') for e in errors])
        return {'same_lemma': 0, 'shared_gloss': 0, 'model': 0, 'default': len(errors)}

    err = {**DETECTOR_OK['errors'][0], 'explanation_variant': raw_variant}
    if raw_variant is None:
        err.pop('explanation_variant')
    result = _run_v6(monkeypatch, {'tier1-slug': {**DETECTOR_OK, 'errors': [err]}, 'tier2-slug': VERIFIER_OK},
                     resolver=_resolver)

    assert len(result['errors']) == 1
    assert calls == [[None]]


def test_v6_real_resolver_db_failure_degrades_to_default(monkeypatch):
    """db=None: the dictionary read fails → wrong_word / basis default; grade completes."""
    result = _run_v6(monkeypatch, {'tier1-slug': DETECTOR_OK, 'tier2-slug': VERIFIER_OK})

    assert result['overall_band'] is not None
    assert result['errors'][0]['explanation_variant'] == 'wrong_word'
    assert result['grader_trace']['variant_basis'] == {
        'same_lemma': 0, 'shared_gloss': 0, 'model': 0, 'default': 1}


def test_v6_verifier_retype_clears_the_variant(monkeypatch):
    """A word_choice error the Verifier re-types to tense_aspect must not keep a
    variant (dt_error_instance CHECK ties the variant to word_choice)."""
    detector = {**DETECTOR_OK, 'errors': [{**DETECTOR_OK['errors'][0], 'explanation_variant': 1}]}
    verifier = {**VERIFIER_OK, 'verdicts': [{'error_index': 0, 'verdict': 2, 'subtype': 1}]}
    result = _run_v6(monkeypatch, {'tier1-slug': detector, 'tier2-slug': verifier})

    assert result['errors'][0]['subtype'] == 'tense_aspect'
    assert result['errors'][0]['explanation_variant'] is None
    assert sum(result['grader_trace']['variant_basis'].values()) == 0


# ---------------------------------------------------------------------------
# TASK-846: variant-aware Rule templates
# ---------------------------------------------------------------------------

_VARIANTS = ('wrong_word', 'wrong_sense', 'false_synonym')


@pytest.fixture(scope='module')
def v6_seed_taxonomy():
    """The v6 taxonomy exactly as the offline eval harness loads it (TASK-849:
    the `$taxonomy$` literal of the unapplied seed SQL) — proves the variant
    templates are reachable through the same dict the live row will serve."""
    import re
    from pathlib import Path
    seed = Path(__file__).resolve().parents[1] / 'migrations' / 'dt_taxonomy_v6_seed.sql'
    m = re.search(r'\$taxonomy\$(.*?)\$taxonomy\$', seed.read_text(encoding='utf-8'), re.DOTALL)
    return json.loads(m.group(1))


@pytest.mark.parametrize('l1_code', ['en', 'zh', 'ja'])
@pytest.mark.parametrize('variant', _VARIANTS)
def test_render_explanation_uses_variant_template(v6_seed_taxonomy, variant, l1_code):
    tmpl = v6_seed_taxonomy['variant_templates']['word_choice'][variant][l1_code]
    text, used_fallback = grader_cascade.render_explanation(
        v6_seed_taxonomy, 'word_choice', l1_code, 'LF', 'CF', variant=variant)

    assert used_fallback is False
    assert text == tmpl.format(learner_form='LF', corrected_form='CF')
    generic, _ = grader_cascade.render_explanation(v6_seed_taxonomy, 'word_choice', l1_code, 'LF', 'CF')
    assert text != generic  # each variant has its own text, not the generic word_choice one


@pytest.mark.parametrize('cfg_patch', [
    lambda c: c.pop('variant_templates'),                                       # no table at all
    lambda c: c['variant_templates']['word_choice'].pop('false_synonym'),       # variant missing
    lambda c: c['variant_templates']['word_choice']['false_synonym'].pop('zh'),  # L1 missing
    lambda c: c['variant_templates']['word_choice']['false_synonym'].__setitem__('zh', '{nope}'),  # bad placeholder
])
def test_render_explanation_missing_variant_template_falls_back_to_word_choice(cfg_patch):
    cfg = {
        **TAXONOMY_CFG_V5,
        'variant_templates': {'word_choice': {'false_synonym': {'zh': '近义：{learner_form}/{corrected_form}'}}},
    }
    cfg_patch(cfg)
    text, used_fallback = grader_cascade.render_explanation(
        cfg, 'word_choice', 'zh', 'a', 'b', variant='false_synonym')

    assert (text, used_fallback) == ('用词：a → b。', False)


def test_render_explanation_variant_quoting_absent_correction_falls_through():
    cfg = {**TAXONOMY_CFG_V5,
           'variant_templates': {'word_choice': {'wrong_word': {'zh': 'X {corrected_form}'}}}}
    with_variant = grader_cascade.render_explanation(cfg, 'word_choice', 'zh', 'a', '', variant='wrong_word')
    assert with_variant == grader_cascade.render_explanation(cfg, 'word_choice', 'zh', 'a', '')


def test_render_explanation_variant_none_is_unchanged():
    cfg = {**TAXONOMY_CFG_V5,
           'variant_templates': {'word_choice': {'wrong_word': {'zh': 'VARIANT {learner_form}'}}}}
    assert grader_cascade.render_explanation(cfg, 'word_choice', 'zh', 'a', 'b') == ('用词：a → b。', False)


def test_rerender_variant_explanations_updates_rule_and_keeps_application():
    cfg = {**TAXONOMY_CFG_V5,
           'variant_templates': {'word_choice': {'wrong_sense': {'zh': '词义：{learner_form}'}}}}
    errors = [
        {'subtype': 'word_choice', 'learner_form': 'a', 'corrected_form': 'b',
         'explanation': 'old\napp', 'explanation_variant': 'wrong_sense',
         'explanation_parts': {'rule': 'old', 'application': 'app'}},
        {'subtype': 'tense_aspect', 'learner_form': 'c', 'corrected_form': 'd',
         'explanation': 'keep', 'explanation_variant': None},
        {'subtype': 'tense_aspect', 'learner_form': 'e', 'corrected_form': 'f', 'explanation': 'keep v5'},
    ]
    assert grader_cascade.rerender_variant_explanations(errors, cfg, 'zh') == 1
    assert errors[0]['explanation_parts']['rule'] == '词义：a'
    assert errors[0]['explanation'] == '词义：a\napp'
    assert errors[1]['explanation'] == 'keep' and errors[2]['explanation'] == 'keep v5'


def test_v6_grade_renders_variant_template_before_explainer(monkeypatch):
    """End to end: the resolved variant re-renders the Rule layer, and the explainer
    is handed that text (it scaffolds explanation_parts.rule from it)."""
    cfg = {**TAXONOMY_CFG_V6, 'variant_templates': {'word_choice': {
        'false_synonym': {'zh': '近义：{learner_form} ≠ {corrected_form}。'}}}}
    seen = []

    def _resolver(db, errors, **kw):
        for e in errors:
            e['explanation_variant'] = 'false_synonym' if e['subtype'] == 'word_choice' else None
        return {'same_lemma': 0, 'shared_gloss': 1, 'model': 0, 'default': 0}

    _v2_setup(monkeypatch, {'tier1-slug': DETECTOR_OK, 'tier2-slug': VERIFIER_OK})
    monkeypatch.setattr(grader_cascade, 'get_active_taxonomy', lambda db: cfg)
    monkeypatch.setattr(grader_cascade.word_choice_variant, 'resolve_variants', _resolver)

    def _fake_explainer(db, *, errors, **kw):
        seen.extend(dict(e) for e in errors)
        for e in errors:
            e['explanation_parts'] = {'rule': e['explanation'], 'application': None}
        return errors, 0, 0, None
    monkeypatch.setattr(grader_cascade.explainer, 'attach_explanations', _fake_explainer)

    result = grader_cascade.grade_submission(
        db=None, passage_id=99, gold_l2=_ten_word_gold(), reproduction=_ten_word_repro_one_wrong(),
        l2_language_id=2, l1_language_id=1, age_tier=3,
    )
    assert seen[0]['explanation'] == '近义：totallydifferent ≠ word9。'
    assert result['errors'][0]['explanation'] == '近义：totallydifferent ≠ word9。'
    assert result['errors'][0]['explanation_parts']['rule'] == '近义：totallydifferent ≠ word9。'


def test_v5_grade_ignores_variant_templates(monkeypatch):
    """A v5 taxonomy row that somehow carries variant_templates still renders the
    plain word_choice template — no variant is ever set under v5."""
    _v2_setup(monkeypatch, {'tier1-slug': DETECTOR_OK, 'tier2-slug': VERIFIER_OK})
    cfg = {**TAXONOMY_CFG_V5, 'variant_templates': {'word_choice': {
        'wrong_word': {'zh': 'VARIANT'}}}}
    monkeypatch.setattr(grader_cascade, 'get_active_taxonomy', lambda db: cfg)
    result = grader_cascade.grade_submission(
        db=None, passage_id=99, gold_l2=_ten_word_gold(), reproduction=_ten_word_repro_one_wrong(),
        l2_language_id=2, l1_language_id=1, age_tier=3,
    )
    assert result['errors'][0]['explanation'].startswith('用词：totallydifferent → word9。')


# ---------------------------------------------------------------------------
# Verdict merge rules
# ---------------------------------------------------------------------------

def test_v2_verdict_reject_drops_error_and_counts(monkeypatch):
    verifier = {**VERIFIER_OK, 'verdicts': [{'error_index': 0, 'verdict': 1}]}
    result = _run_v2(monkeypatch, {'tier1-slug': DETECTOR_OK, 'tier2-slug': verifier})

    assert result['errors'] == []              # rejected -> not shown
    assert result['grader_trace']['rejected_count'] == 1
    assert result['scores']['fidelity'] == 4   # penalty gone -> full band
    assert result['provisional'] is False


def test_v2_verdict_adjust_changes_severity_and_bands(monkeypatch):
    # Adjust the word_choice error from major -> critical.
    verifier = {**VERIFIER_OK, 'verdicts': [{'error_index': 0, 'verdict': 2, 'severity': 2}]}
    result = _run_v2(monkeypatch, {'tier1-slug': DETECTOR_OK, 'tier2-slug': verifier})

    assert result['errors'][0]['severity'] == 'critical'
    assert result['scores']['fidelity'] == 1          # penalty 25 > t2(15) -> band 1
    assert result['scores']['understandability'] == 2  # und penalty 25 -> band 2


def test_v2_missing_verdict_defaults_to_confirm(monkeypatch):
    verifier = {**VERIFIER_OK, 'verdicts': []}  # no verdict for error 0
    result = _run_v2(monkeypatch, {'tier1-slug': DETECTOR_OK, 'tier2-slug': verifier})

    assert len(result['errors']) == 1  # kept via default-confirm
    assert result['grader_trace']['rejected_count'] == 0


def test_v2_unknown_verdict_index_dropped(monkeypatch):
    # A reject aimed at a non-existent index must be ignored (not applied to error 0).
    verifier = {**VERIFIER_OK, 'verdicts': [{'error_index': 9, 'verdict': 1}]}
    result = _run_v2(monkeypatch, {'tier1-slug': DETECTOR_OK, 'tier2-slug': verifier})

    assert len(result['errors']) == 1              # error 0 still confirmed by default
    assert result['grader_trace']['rejected_count'] == 0


# ---------------------------------------------------------------------------
# Judgment evidence gate + renormalization
# ---------------------------------------------------------------------------

def test_v2_judgment_without_evidence_is_discarded_and_renormalized(monkeypatch):
    verifier = {
        **VERIFIER_OK,
        'judgments': {
            'naturalness': {'band': 1, 'evidence_spans': []},       # no evidence -> discarded
            'range': {'band': 3, 'evidence_spans': [[0, 5]]},
        },
    }
    result = _run_v2(monkeypatch, {'tier1-slug': DETECTOR_OK, 'tier2-slug': verifier})

    assert 'naturalness' not in result['scores']   # dropped -> not scored
    assert 'range' in result['scores']
    # Overall renormalizes over the remaining dims (its evidence-free band 1 for
    # naturalness never pulls the mean down).
    assert result['overall_band'] == 4
    assert result['provisional'] is False


# ---------------------------------------------------------------------------
# Failure matrix (§2)
# ---------------------------------------------------------------------------

def test_v2_detector_fail_verifier_detects_from_empty(monkeypatch):
    verifier = {
        'confidence': 0.9, 'verdicts': [], 'added_errors': [dict(_ADDED_ERROR)],
        'judgments': {
            'naturalness': {'band': 2, 'evidence_spans': [[0, 5]]},
            'range': {'band': 2, 'evidence_spans': [[6, 11]]},
        },
    }
    result = _run_v2(monkeypatch, {'tier1-slug': 'not json at all', 'tier2-slug': verifier})

    assert len(result['errors']) == 1              # detected by the verifier's added_errors
    assert result['provisional'] is True
    trace = result['grader_trace']
    assert trace['framework_version'] == 2
    assert 'detector' in trace['reason']


def test_v2_verifier_fail_uses_unverified_detector_errors_renormalized(monkeypatch):
    result = _run_v2(monkeypatch, {'tier1-slug': DETECTOR_OK, 'tier2-slug': 'not json'})

    assert len(result['errors']) == 1              # detector errors shown unverified
    assert result['provisional'] is True
    # No judgments -> naturalness/range omitted from the (renormalized) mean.
    assert 'naturalness' not in result['scores']
    assert 'range' not in result['scores']
    assert result['scores']['fidelity'] == 3       # derived scoring still ran
    assert 'verifier' in result['grader_trace']['reason']


def test_v2_both_fail_no_scores_provisional_diff_only(monkeypatch):
    result = _run_v2(monkeypatch, {'tier1-slug': 'x', 'tier2-slug': 'y'})

    assert result['scores'] == {}
    assert result['overall_band'] is None          # never a silent full-marks default
    assert result['errors'] == []
    assert result['provisional'] is True
    assert result['diff']                          # tier-0 diff still surfaced
    reason = result['grader_trace']['reason']
    assert 'detector' in reason and 'verifier' in reason


# ---------------------------------------------------------------------------
# Highlights cap
# ---------------------------------------------------------------------------

def test_v2_highlights_capped_at_three(monkeypatch):
    detector = {
        **DETECTOR_OK,
        'highlights': [{'span_repro': [i, i + 3], 'reason': i % 4} for i in range(0, 25, 5)],  # 5
    }
    result = _run_v2(monkeypatch, {'tier1-slug': detector, 'tier2-slug': VERIFIER_OK})

    assert len(result['highlights']) == 3


# ---------------------------------------------------------------------------
# No tier-3 arbiter: a rejecting, low-confidence Verifier stands
# ---------------------------------------------------------------------------

def test_v2_never_calls_tier3(monkeypatch):
    # Verifier rejects the only error at low confidence; there is no arbiter
    # re-adjudication, so tier3 is never resolved/called.
    verifier = {
        'confidence': 0.2, 'verdicts': [{'error_index': 0, 'verdict': 1}],
        'added_errors': [], 'judgments': VERIFIER_OK['judgments'],
    }
    captured = []
    result = _run_v2(monkeypatch, {'tier1-slug': DETECTOR_OK, 'tier2-slug': verifier}, captured=captured)

    assert not any(c['model'] == 'tier3-slug' for c in captured)
    assert 'arbiter' not in result['grader_trace']
    assert result['errors'] == []                  # verifier's rejection stands


