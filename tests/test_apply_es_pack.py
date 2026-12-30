"""scripts/apply_es_pack.py finds live meanings, adds only, and the Spanish A1 and A2 pack is whole."""

import copy
import csv
import json
import lzma
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import apply_es_pack as mod
from tests.test_apply_zh_hsk_exercises import DB

ROOT = Path(__file__).resolve().parents[1]
ES, EN = 5, 2


@pytest.fixture(scope='module')
def meanings():
    return mod.read_meanings()


@pytest.fixture(scope='module')
def sets():
    return mod.read_sets()


def test_every_planned_word_has_a_meaning(meanings):
    planned = Counter()
    for level in ('A1', 'A2'):
        with open(ROOT / f'data/language_packs/es/wordlists/{level}.tsv', encoding='utf-8', newline='') as fh:
            planned.update((r['word'], r['part_of_speech'], level) for r in csv.DictReader(fh, delimiter='\t'))
    assert planned == Counter((m['lemma'], m['pos'], m['level']) for m in meanings)
    assert len({(m['lemma'], m['tl_standard']) for m in meanings}) == len(meanings)


def test_sets_are_whole(sets, meanings):
    known = {(m['lemma'], m['pos'], m['level'], m['tl_standard']) for m in meanings}
    assert all((e['word'], e['pos'], e['level'], e['definition']) in known for e in sets)
    assert len({(e['word'], e['pos']) for e in sets}) == len(sets) == 1965
    assert mod.bad_sets(sets) == 0
    broken = copy.deepcopy(sets[0]['assets'])
    broken['prompt2_exercises_A']['level_3']['options'].pop()
    assert mod.problems(broken)


def test_answers_fit_their_sentences(sets):
    for e in sets:
        sentences = [s['text'] for s in e['assets']['prompt1_core']['sentences']]
        for v in 'AB':
            p2, p3, extra = (e['assets'][f'{k}_{v}'] for k in ('prompt2_exercises', 'prompt3_transforms', 'llm_types'))
            blocks = [p2['level_3'], *filter(None, [p3.get('level_4'), extra.get('preposition_selection')])]
            assert all(b['correct_answer'] in sentences[b['sentence_index']] for b in blocks), e['word']
            assert p3['level_7']['incorrect_sentence'] not in sentences
            assert not {w['text'] for w in p2['level_6']['wrong_sentences']} & set(sentences), e['word']


def _db(**extra):
    row = {'id': 7, 'vocab_id': 1, 'definition': 'a', 'sense_rank': 1, 'definition_language_id': ES,
           'definition_level': 'standard', 'source_ref': mod.SENSE_REF}
    return DB(dim_languages=[{'id': EN, 'language_code': 'en'}, {'id': ES, 'language_code': 'es'}],
              dim_vocabulary=[{'id': 1, 'lemma': 'solo', 'language_id': ES}],
              dim_word_senses=[{**row, **extra}])


def test_plan_ranks_and_leaves_other_meanings_alone():
    pack = [{'lemma': 'solo', 'tl_standard': 'a'}, {'lemma': 'solo', 'tl_standard': 'b'},
            {'lemma': 'bajo', 'tl_standard': 'c'}, {'lemma': 'bajo', 'tl_standard': 'd'}]
    live = mod.Live(_db(), ['solo', 'bajo'], ES)
    assert [(w, r) for _, w, r in mod.plan_meanings(live, pack)] == [('live', 0), ('new', 2), ('new', 1), ('new', 2)]
    live = mod.Live(_db(source_ref='someone else', definition='x'), ['solo'], ES)
    assert [w for _, w, _ in mod.plan_meanings(live, pack[:2])] == ['left alone', 'left alone']


def test_rows_fit_the_table_rules(meanings):
    allowed = {'noun', 'verb', 'adjective', 'adverb', 'pronoun', 'preposition', 'conjunction', 'particle', 'idiom',
               'phrase', 'numeral', 'auxiliary', 'determiner', 'interjection', 'other'}
    assert {mod.vocab_row(m, ES)['part_of_speech'] for m in meanings} <= allowed
    rows = mod.sense_rows(meanings[0], 1, 1, ES, EN)
    assert [(r['definition_language_id'], r['definition_level']) for r in rows] == [
        (ES, 'simple'), (ES, 'standard'), (EN, 'simple'), (EN, 'standard')]


def test_no_step_runs_without_the_language_row():
    with pytest.raises(SystemExit):
        mod.language_ids(DB(dim_languages=[{'id': EN, 'language_code': 'en'}]))


def test_dry_run_writes_nothing(meanings):
    args = SimpleNamespace(level=['A1'], limit=5, apply=False)
    assert mod.cmd_meanings(_db(), args) == 0  # DB has no insert: a write would fail


def test_test_bundle():
    folder = ROOT / 'data/offline_tests/es-2026-12-30-a1-a2'
    manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
    with lzma.open(folder / manifest['file'], 'rt', encoding='utf-8') as fh:
        tests = [json.loads(line) for line in fh]
    topics = (folder / 'topics.sql').read_text(encoding='utf-8')
    assert len(tests) == manifest['tests'] == 110
    for t in tests:
        assert t['topic_id'] in topics and len(t['questions']) == 5
        for q in t['questions']:
            assert len(set(q['choices'])) == 4 and q['choices'][q['correct_answer_index']] == q['answer']
