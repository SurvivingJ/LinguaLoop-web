"""Glosses from the loaded pool, lazy dual-translation materials (efficiency review 2026-12-19)."""

from services.vocabulary import gloss_lookup
from services.vocabulary_ladder import definition_serving as ds


class _NoDB:
    def table(self, name):
        raise AssertionError('database read although the pool is loaded')


def _pool_with(glosses):
    pool = ds.GlossPool(language_id=3, gloss_language_id=2)
    pool.glosses = glosses
    return pool


def test_glosses_come_from_a_loaded_pool(monkeypatch):
    ds.reset_cache()
    ds._pools[(3, 2)] = _pool_with({(7, 1): {'standard': 'to eat'}})
    rows = [{'vocab_id': 7, 'sense_rank': 1, 'definition_level': 'standard',
             'definition': '食べる', 'language_id': 3},
            {'vocab_id': 8, 'sense_rank': 1, 'definition_level': 'standard',
             'definition': '飲む', 'language_id': 3}]
    gloss_lookup.apply_definition_language_preference(_NoDB(), rows, 2)
    assert rows[0]['definition'] == 'to eat' and rows[0]['definition_is_gloss'] is True
    assert rows[1]['definition'] == '飲む' and rows[1]['definition_is_gloss'] is False
    ds.reset_cache()


def test_without_a_pool_the_database_is_read(monkeypatch):
    ds.reset_cache()
    read = []

    class _Q:
        def __getattr__(self, name):
            return lambda *a, **k: self

        def execute(self):
            read.append(1)
            return type('R', (), {'data': [{'vocab_id': 7, 'sense_rank': 1,
                                            'definition_level': 'standard', 'definition': 'to eat'}]})

    class _DB:
        def table(self, name):
            return _Q()

    rows = [{'vocab_id': 7, 'sense_rank': 1, 'definition_level': 'standard',
             'definition': '食べる', 'language_id': 3}]
    gloss_lookup.apply_definition_language_preference(_DB(), rows, 2)
    assert read and rows[0]['definition'] == 'to eat'


def test_cached_pool_never_loads():
    ds.reset_cache()
    assert ds.cached_pool(3, 2) is None
    ds._pools[(3, 2)] = ds.GlossPool(language_id=3, gloss_language_id=2, ok=False)
    assert ds.cached_pool(3, 2) is None            # a failed load is not served
    ds.reset_cache()


def test_dt_next_inputs_build_materials_only_when_asked(monkeypatch):
    from routes import dual_translation as dt
    built = []
    real = dt._materials_from_rows
    monkeypatch.setattr(dt, '_materials_from_rows', lambda tid, rows, ag=(): built.append(tid) or real(tid, rows, ag))
    data = {'l1': 2, 'l2': 3, 'tests': [
        {'id': 't1', 'at': True, 'rows': [[1, 0, True, True, 0.5, 10]]},
        {'id': 't2', 'at': False, 'rows': [[2, 0, True, True, 0.5, 10]]},
        {'id': 't3', 'at': False, 'rows': [[3, 0, True, True, 0.5, 10]]},
    ]}
    inputs = dt._NextInputs('u1', data)
    assert built == []
    assert inputs.test_meta('t2')['id'] == 't2' and inputs.test_meta('nope') is None
    out = inputs.materials([{'id': 't2'}])
    assert list(out) == ['t2'] and built == ['t2']
    inputs.materials([{'id': 't2'}, {'id': 'missing'}])
    assert built == ['t2']                           # built once, unknown ids skipped
