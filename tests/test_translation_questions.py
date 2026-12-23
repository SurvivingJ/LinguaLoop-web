"""Checking and repairing "pick the translation" questions (services/translation_questions.py)."""

import threading

import pytest

from services import translation_questions as tq
from services.exercise_content import store
from services.exercise_generation.judges.base import JudgeUnavailable
from services.exercise_generation.judges.translation_uniqueness import (
    OptionVerdict, QuestionVerdict, UnreadableVerdict,
)
from services.vocabulary_ladder.script_converter import ScriptConverter
from services.vocabulary_ladder.script_serving import VARIANT_TRADITIONAL, select_script_fields

ZH, EN = 1, 2
ZH_Q = {'tl_sentence': '他昨天买了一本书。', 'correct_nl': 'He bought a book yesterday.',
        'options': ['He bought a book yesterday.', 'He sold a book yesterday.',
                    'He bought a pen yesterday.'],
        'nl_language': 'en', 'source_test_id': 't1'}
EN_COPY = {'tl_sentence': 'Time **is** money.', 'correct_nl': 'Time is money.',
           'options': ['Time is money.', 'Time was money.', 'Time will be money.'],
           'nl_language': 'en'}


@pytest.fixture()
def model(monkeypatch):
    """A model with bad options and scripted rewrites. Records what it was asked."""
    class Model:
        bad, bad_answers, rewrites, checks, asked = {}, set(), [], [], []
    m = Model()
    m.bad, m.bad_answers, m.rewrites, m.checks, m.asked = {}, set(), [], [], []

    def check(db, sentence, answer, wrong, language_id, nl):
        m.checks.append((sentence, answer, tuple(wrong), nl))
        return QuestionVerdict(answer not in m.bad_answers, tuple(
            OptionVerdict(o, m.bad.get(o, 5), False, True) for o in wrong), 'm', 3)

    def call(prompt, **kwargs):
        m.asked.append(prompt)
        out = m.rewrites.pop(0)
        if isinstance(out, Exception):
            raise out
        return out

    monkeypatch.setattr(tq, 'check_translation_question', check)
    monkeypatch.setattr(tq.ScriptConverter, 'from_db', lambda db: ScriptConverter({}))
    monkeypatch.setattr(tq, 'call_llm', call)
    monkeypatch.setattr(tq, 'get_template_config', lambda *a: {
        'template': '{tl_sentence}|{nl_language}|{correct_translation}',
        'model': 'm', 'provider': 'openrouter', 'version': 2})
    return m


# --- faults that need no model -------------------------------------------------

@pytest.mark.parametrize('change,language,fault', [
    ({}, 'zh', None),
    ({'correct_nl': '他昨天买了一本书'}, 'zh', 'copied_sentence'),
    ({'correct_nl': '昨天他买了书。'}, 'zh', 'same_language'),
    ({'correct_nl': 'He got a book.'}, 'zh', 'answer_missing'),
    ({'options': ZH_Q['options'] + ['he sold a book yesterday']}, 'zh', 'repeated_option'),
    ({'options': ZH_Q['options'][:2]}, 'zh', 'too_few_options'),
    ({'options': ZH_Q['options'] + ['他卖了书。']}, 'zh', 'mixed_languages'),
])
def test_structural_faults(change, language, fault):
    faults = tq.structural_faults({**ZH_Q, **change}, language)
    assert faults == [] if fault is None else fault in faults


# --- one question ---------------------------------------------------------------

def test_a_fair_question_passes_unchanged(model):
    assert tq.check_question(None, ZH_Q, ZH) == tq.Result('passed', None, [])
    assert model.asked == []


def test_a_second_correct_option_is_replaced_and_the_answer_kept(model):
    model.bad = {'He sold a book yesterday.': 1}
    model.rewrites = [{'answer': 'ignored', 'wrong': [
        'He read a book yesterday.', 'She bought a book yesterday.',
        'He bought two books yesterday.', 'He bought a book today.']}]
    result = tq.check_question(None, ZH_Q, ZH)
    assert (result.outcome, result.faults) == ('repaired', ['also_correct'])
    assert result.content['correct_nl'] == ZH_Q['correct_nl']
    assert result.content['options'] == [
        ZH_Q['correct_nl'], 'He read a book yesterday.', 'She bought a book yesterday.',
        'He bought two books yesterday.']
    assert result.content['source_test_id'] == 't1'
    assert len(model.checks) == 2              # the replacements were checked too


def test_a_copied_sentence_gets_a_real_translation(model):
    model.rewrites = [{'answer': '时间就是金钱。', 'wrong': ['时间就是生命。', '金钱买不到时间。']}]
    result = tq.check_question(None, EN_COPY, EN)
    assert result.outcome == 'repaired' and 'copied_sentence' in result.faults
    assert result.content['nl_language'] == 'zh'
    assert result.content['options'] == ['时间就是金钱。', '时间就是生命。', '金钱买不到时间。']
    assert result.content['tl_sentence'] == 'Time is money.'     # no asterisks on screen
    assert model.asked == ['Time is money.|Chinese|-']


def test_a_wrong_answer_is_rewritten(model):
    model.bad_answers = {ZH_Q['correct_nl']}
    model.rewrites = [{'answer': 'He purchased a book yesterday.', 'wrong': ['He lost it.', 'He found it.']}]
    result = tq.check_question(None, ZH_Q, ZH)
    assert result.content['correct_nl'] == 'He purchased a book yesterday.'
    assert model.asked[0].endswith('|-')


def test_good_options_add_up_over_two_attempts(model):
    model.bad = {'He sold a book yesterday.': 1, 'x': 2}
    model.rewrites = [{'answer': '', 'wrong': ['x', 'one']}, {'answer': '', 'wrong': ['One!', 'two']}]
    result = tq.check_question(None, ZH_Q, ZH)
    assert result.content['options'][1:] == ['one', 'two']


def test_a_question_that_cannot_be_repaired_keeps_its_content(model):
    model.bad = {'He sold a book yesterday.': 1, 'x': 1}
    model.rewrites = [{'answer': '', 'wrong': ['x']}] * 2
    assert tq.check_question(None, ZH_Q, ZH) == tq.Result('unrepaired', None, ['also_correct'])


def test_an_answer_in_the_wrong_language_is_not_used(model):
    model.rewrites = [{'answer': 'Time is cash.', 'wrong': ['a']}]
    with pytest.raises(UnreadableVerdict):
        tq.check_question(None, EN_COPY, EN)


def test_a_failed_rewrite_call_is_an_outage(model):
    model.rewrites = [RuntimeError('key expired')]
    with pytest.raises(JudgeUnavailable):
        tq.check_question(None, EN_COPY, EN)


# --- the run --------------------------------------------------------------------

class FakeDb:
    """Records the row updates."""
    def __init__(self):
        self.updates = {}

    def table(self, name):
        assert name == 'exercises'
        return self

    def update(self, values):
        self.values = values
        return self

    def eq(self, column, value):
        assert column == 'id'
        self.updates[value] = self.values
        return self

    def execute(self):
        return self


@pytest.fixture()
def world(monkeypatch, model):
    class World:
        db, rows, writes, conflict = FakeDb(), [], [], False
    w = World()
    w.db, w.rows, w.writes = FakeDb(), [], []

    def write(db, sense_id, language_id, *, update_contents, expected_version):
        if w.conflict:
            raise store.ContentWriteConflict('newer')
        w.writes.append((sense_id, sorted(update_contents), expected_version))

    monkeypatch.setattr(tq, 'unchecked_rows', lambda db, limit, **kw: w.rows[:limit])
    monkeypatch.setattr(tq.store, 'hydrate', lambda rows, **kw: None)
    monkeypatch.setattr(tq.store, 'write_sense', write)
    return w


def row(id_, sense, content, language=ZH, **tags):
    return {'id': id_, 'word_sense_id': sense, 'language_id': language, 'content_version': 4,
            'tags': tags, 'content': content}


def test_results_are_tagged_and_only_changed_content_is_written(world, model):
    model.rewrites = [{'answer': '时间就是金钱。', 'wrong': ['时间就是生命。', '金钱买不到时间。']}]
    world.rows = [row('a', 1, ZH_Q, source_id=9), row('b', 2, EN_COPY, EN)]
    counts = tq.run(world.db, limit=10)
    assert (counts['found'], counts['passed'], counts['repaired']) == (2, 1, 1)
    assert world.writes == [(2, ['b'], 4)]
    assert world.db.updates['a'] == {'tags': {'source_id': 9, 'translation_check': {
        'version': tq.CHECK_VERSION, 'result': 'passed', 'faults': []}}}
    assert world.db.updates['b']['tags']['translation_check']['result'] == 'repaired'


def test_no_run_ever_touches_is_active(world, model):
    model.bad = {o: 1 for o in ZH_Q['options']}
    model.rewrites = [{'answer': '', 'wrong': ['He sold a book yesterday.']}] * 2
    world.rows = [row('a', 1, ZH_Q)]
    assert tq.run(world.db, limit=10)['unrepaired'] == 1
    assert set(world.db.updates['a']) == {'tags'}


def test_a_dry_run_stores_nothing(world, model):
    seen = []
    world.rows = [row('a', 1, {**ZH_Q, 'tl_sentence': '他**昨天**买了一本书。'})]
    tq.run(world.db, limit=10, apply=False, on_result=lambda r, result: seen.append(r['id']))
    assert (seen, world.writes, world.db.updates) == (['a'], [], {})


def test_a_word_changed_meanwhile_stays_unchecked(world, model):
    world.conflict = True
    world.rows = [row('a', 1, {**ZH_Q, 'tl_sentence': '他**昨天**买了一本书。'})]
    assert tq.run(world.db, limit=10)['changed_meanwhile'] == 1
    assert world.db.updates == {}


def test_an_outage_stops_the_run_and_keeps_what_was_done(world, model):
    model.rewrites = [RuntimeError('key expired')]
    world.rows = [row('a', 1, ZH_Q), row('b', 2, EN_COPY, EN), row('c', 3, ZH_Q)]
    counts = tq.run(world.db, limit=10)
    assert counts['model_unavailable'] == 1
    assert set(world.db.updates) == {'a'}


def test_an_unusable_reply_leaves_only_that_question(world, model):
    model.rewrites = [{'nothing': 'useful'}]
    world.rows = [row('b', 2, EN_COPY, EN), row('c', 3, ZH_Q)]
    counts = tq.run(world.db, limit=10)
    assert (counts['unreadable'], counts['passed']) == (1, 1)
    assert set(world.db.updates) == {'c'}


def test_the_time_limit_stops_new_words(world, model):
    world.rows = [row('a', 1, ZH_Q)]
    assert tq.run(world.db, limit=10, seconds=0) == {'found': 1}


def test_workers_check_every_word_once(world, model):
    world.rows = [row(f'q{i}', i + 1, ZH_Q) for i in range(20)]
    names = set()
    counts = tq.run(world.db, limit=99, workers=4,
                    on_result=lambda *a: names.add(threading.current_thread().name))
    assert counts['passed'] == 20 and len(world.db.updates) == 20
    assert all(n.startswith('translation-check') for n in names)


def test_the_nightly_job_is_bounded(monkeypatch):
    seen = {}
    monkeypatch.setattr('services.supabase_factory.get_supabase_admin', lambda: 'db')
    monkeypatch.setattr(tq, 'run', lambda db, **kw: seen.update(kw, db=db) or {})
    tq.run_nightly()
    assert seen == {'db': 'db', 'limit': tq.NIGHTLY_LIMIT, 'seconds': tq.NIGHTLY_SECONDS}


def test_a_failed_upload_skips_that_word_and_the_run_carries_on(world, model, monkeypatch):
    written = []

    def write(db, sense_id, language_id, *, update_contents, expected_version):
        if sense_id == 1:
            raise store.ContentStorageError('timed out')
        written.append(sense_id)

    monkeypatch.setattr(tq.store, 'write_sense', write)
    marked = {**ZH_Q, 'tl_sentence': '他**昨天**买了一本书。'}
    world.rows = [row('a', 1, marked), row('b', 2, marked)]
    counts = tq.run(world.db, limit=10)
    assert written == [2]
    assert (counts['storage_failed'], counts['passed']) == (1, 1)
    assert set(world.db.updates) == {'b'}


# --- the Traditional copy ------------------------------------------------------

def served(content):
    return select_script_fields(content, VARIANT_TRADITIONAL, ZH)


def with_old_copy(content):
    return {**content, 'hant': {**content, 'tl_sentence': '他昨天買了一本書。', 'correct_nl': 'An old answer.',
                                'options': ['An old answer.', 'Old b.', 'Old c.']}}


def test_a_repair_also_replaces_the_traditional_copy(model):
    old = with_old_copy(ZH_Q)
    model.bad_answers = {ZH_Q['correct_nl']}
    model.rewrites = [{'answer': 'He bought a book yesterday, it is said.',
                       'wrong': ['He sold a book yesterday.', 'She bought a book yesterday.']}]
    new = tq.check_question(None, old, ZH).content
    out = served(new)
    assert out['options'] == new['options'] and out['correct_nl'] in out['options']
    assert '買' in out['tl_sentence'] and 'hant' not in new['hant']


def test_a_tidied_question_gets_a_new_traditional_copy(model):
    new = tq.check_question(None, with_old_copy({**ZH_Q, 'tl_sentence': '他**昨天**买了一本书。'}), ZH).content
    assert new['hant']['options'] == new['options'] and '*' not in new['hant']['tl_sentence']


def test_a_traditional_sentence_corrected_by_hand_is_kept(model):
    old = {**ZH_Q, 'tl_sentence': '先铺一层**干**树叶。',
           'hant': {**ZH_Q, 'tl_sentence': '先鋪一層**乾**樹葉。'}}
    assert tq.check_question(None, old, ZH).content['hant']['tl_sentence'] == '先鋪一層乾樹葉。'


def test_an_old_copy_is_dropped_when_a_new_one_cannot_be_made(model, monkeypatch):
    def broken(db):
        raise RuntimeError('no converter')
    monkeypatch.setattr(tq.ScriptConverter, 'from_db', broken)
    new = tq.check_question(None, with_old_copy({**ZH_Q, 'tl_sentence': '他**昨天**买了一本书。'}), ZH).content
    assert 'hant' not in new and served(new)['options'] == new['options']


def test_english_questions_get_no_traditional_copy(model):
    model.rewrites = [{'answer': '时间就是金钱。', 'wrong': ['时间就是生命。', '金钱买不到时间。']}]
    assert 'hant' not in tq.check_question(None, EN_COPY, EN).content
