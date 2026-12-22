"""scripts/fill_ladder_gaps.py writes only what a word lacks (TASK-1372)."""

from unittest.mock import MagicMock

import pytest

import scripts.fill_ladder_gaps as mod

CORE = {'sentences': [{'text': f's{i}'} for i in range(10)]}
GAP = {'sense_id': 5, 'language_id': 1, 'levels': [1, 2, 3, 6, 7], 'have': [1, 2, 6], 'missing': {'meaning_recall'}}


def _row(level):
    return {'ladder_level': level, 'exercise_type': 't', 'word_asset_id': 9}


@pytest.fixture
def run(monkeypatch):
    """fill() with a renderer that accepts level 3 only on the given attempts."""
    def go(gap=GAP, accept=(1, 2), assets=None, apply=True):
        calls, written = [], []

        class Renderer:
            def __init__(self, db):
                pass

            def _load_assets(self, sid):
                return {'prompt1_core': CORE} if assets is None else assets

            def build_rows(self, sid, lang, levels=None):
                if levels is None:
                    return [_row(lv) for lv in (1, 2, 3, 7, None)]
                calls.append(levels)
                return [_row(3), _row(1)] if len(calls) in accept else []

        monkeypatch.setattr(mod, 'LadderExerciseRenderer', Renderer)
        monkeypatch.setattr(mod, '_new_material', lambda *a: ({}, {}))
        monkeypatch.setattr(mod, 'VocabAssetPipeline', MagicMock())
        monkeypatch.setattr(mod.store, 'write_sense', lambda db, s, lang, insert_rows: written.extend(insert_rows))
        return mod.fill(None, gap, 6, apply), calls, written
    return go


def test_missing_families():
    assert mod.missing_families([1, 2, 3, 6, 7], [2, 7]) == {'meaning_recall'}
    assert mod.missing_families([1, 2], []) == {'form_recognition'}


def test_only_the_missing_level_is_written(run):
    _, calls, written = run()
    assert calls == [{3}, {3}]
    assert [r['ladder_level'] for r in written] == [3, 3]       # never a second level 1


def test_it_tries_other_sentences_and_stops_at_the_first_success_after_two(run):
    _, calls, written = run(accept=(4,))
    assert len(calls) == 4 and len(written) == 1


def test_a_word_the_judges_never_accept_is_reported_and_nothing_is_written(run):
    line, calls, written = run(accept=())
    assert len(calls) == 6 and written == [] and "STILL MISSING ['meaning_recall']" in line


def test_a_word_without_ladder_exercises_is_rendered_from_its_stored_assets(run):
    gap = {**GAP, 'have': [], 'missing': {'form_recognition', 'meaning_recall', 'semantic_discrimination'}}
    line, calls, written = run(gap)
    assert calls == [] and [r['ladder_level'] for r in written] == [1, 2, 3, 7] and 'STILL' not in line


def test_no_core_and_no_apply_write_nothing(run):
    assert run(assets={})[0].startswith('no stored assets')
    assert run(apply=False)[2] == []


@pytest.mark.parametrize('apply', [True, False])
def test_out_of_date_rows_are_refreshed(monkeypatch, apply):
    """5 became a function word; 6 is right already; 7 is a proper noun and is left alone."""
    row = lambda sid, levels: {'user_id': 'u', 'sense_id': sid, 'active_levels': levels,  # noqa: E731
                               'dim_word_senses': {'dim_vocabulary': {'language_id': 1}}}
    monkeypatch.setattr(mod, 'paginate', lambda q: [row(5, [1, 2, 3, 4]), row(6, [1, 2]), row(7, [1])])
    monkeypatch.setattr(mod, 'active_levels_for_senses', lambda db, ids, lang: {5: [1, 2, 3], 6: [1, 2], 7: []})
    db = MagicMock()
    assert mod.refresh_rows(db, None, apply) == [(5, [1, 2, 3, 4], [1, 2, 3])]
    assert db.table.return_value.update.call_count == (1 if apply else 0)
