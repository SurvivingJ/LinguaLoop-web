"""scripts/apply_ja_jlpt_pack.py adds missing meanings only, and its pack files are whole."""

import json

import pytest

from scripts import apply_ja_jlpt_pack as mod


class Live:
    def __init__(self, vocab, senses):
        self.vocab, self.senses = vocab, senses

    of = mod.Live.of
    matching = mod.Live.matching


def _meaning(**extra):
    return {'lemma': '本', 'reading': 'ほん', 'pos': 'noun', 'confidence': 0.9, 'example': 'れい',
            'ja': {'simple': 'a', 'standard': 'b'}, 'en': {'simple': 'c', 'standard': 'd'},
            'zh': {'simple': 'e', 'standard': 'f'}, **extra}


def _sense(definition, rank=1):
    return {'id': 7, 'vocab_id': 1, 'sense_rank': rank, 'definition': definition}


@pytest.mark.parametrize('vocab, senses, extra, expected', [
    ({}, {}, {}, ('new word', 1)),
    ({'本': 1}, {}, {}, ('first meaning', 1)),
    ({'本': 1}, {1: [_sense('b')]}, {}, ('live', 0)),
    ({'本': 1}, {1: [_sense('other')]}, {}, ('left alone', 0)),
    ({'本': 1}, {1: [_sense('other', 2)]}, {'extra': True}, ('extra meaning', 3)),
])
def test_plan(vocab, senses, extra, expected):
    assert mod.plan_meaning(Live(vocab, senses), _meaning(**extra)) == expected


def test_two_new_meanings_of_one_word_get_different_ranks():
    second = _meaning(extra=True, ja={'simple': 'a', 'standard': 'other'})
    assert [r for _, _, r in mod.plan_pack(Live({}, {}), [_meaning(), second])] == [1, 2]
    seen = Live({'本': 1}, {1: [_sense('x', 4)]})
    assert [r for _, _, r in mod.plan_pack(seen, [_meaning(extra=True), second])] == [5, 6]


def test_six_rows_per_meaning():
    rows = mod.sense_rows(_meaning(), 5, 2)
    keys = {(r['definition_language_id'], r['definition_level']) for r in rows}
    assert len(rows) == len(keys) == 6
    assert {r['sense_rank'] for r in rows} == {2}
    assert all(bool(r['example_sentence']) == (r['definition_language_id'] == 3) for r in rows)


def test_slim_drops_prompts_only():
    item = {'sense_id': 1, 'variants': {'A': {'p2': {'levels': [3], 'prompt': 'long'},
                                              'typed': {'x': {'prompt': 'long', 'sentence_index': 2}}}}}
    assert mod.slim(item)['variants']['A'] == {'p2': {'levels': [3]}, 'typed': {'x': {'sentence_index': 2}}}


@pytest.mark.parametrize('name, ref', [
    ('jlpt_gaps_2026-12-23', 'claude-code:jlpt-pack v1'),
    ('jlpt_more_meanings_2026-12-24', 'claude-code:jlpt-more-meanings v1'),
])
def test_pack_files_are_whole(name, ref, monkeypatch):
    monkeypatch.setattr(mod, 'PACK', mod.PACK)
    monkeypatch.setattr(mod, 'SOURCE_REF', mod.SOURCE_REF)
    mod.use_pack(name)
    assert mod.SOURCE_REF == ref
    meanings = mod.read_jsonl('meanings.jsonl')
    assert meanings
    keys = [(m['lemma'], m['ja']['standard']) for m in meanings]
    assert len(set(keys)) == len(keys)
    firsts = [m['lemma'] for m in meanings if not m.get('extra')]
    assert len(set(firsts)) == len(firsts)
    for m in meanings:
        for key in ('ja', 'en', 'zh'):
            assert m[key]['simple'].strip() and m[key]['standard'].strip(), m['lemma']
        assert m['reading'] and m['example'] and 0 < m['confidence'] <= 1, m['lemma']
    known = set(keys)
    fresh = {d['key'] for d in mod.read_jsonl('new_exercises.jsonl')}
    for e in mod.read_jsonl('exercises.jsonl'):
        assert e.get('archive') or e['new'] in fresh, json.dumps(e, ensure_ascii=False)
        if e.get('definition'):
            assert (e['lemma'], e['definition']) in known, e['lemma']
