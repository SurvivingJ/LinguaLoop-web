"""Unit tests for the dual-translation grading cascade orchestrator (TASK-606).

DB-free and OpenRouter-free: the Tier 0 short-circuit, explanation rendering,
overall band and error decoding. The single-call grader that the cascade
dispatches to has its own tests (test_dual_translation_single_call_grader.py).
Nothing here touches Supabase or OpenRouter. ``DimensionService.get_language_code`` is also mocked since it
otherwise needs a populated class-level cache this test process never loads.
"""

import json
import pytest

from services.dimension_service import DimensionService
from services.dual_translation import grader_cascade, tier0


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


# ---------------------------------------------------------------------------
# Tier 0 short-circuit
# ---------------------------------------------------------------------------

def test_grade_submission_tier0_resolved_short_circuits_no_model_call(monkeypatch):
    def _boom(*a, **k):
        raise AssertionError('should not be called when Tier 0 resolves')

    monkeypatch.setattr(grader_cascade, 'get_active_rubric', _boom)
    monkeypatch.setattr(grader_cascade, 'get_active_taxonomy', _boom)
    from services.dual_translation import single_call_grader
    monkeypatch.setattr(single_call_grader, 'call_structured', _boom)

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
