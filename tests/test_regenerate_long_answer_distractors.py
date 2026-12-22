"""scripts/regenerate_long_answer_distractors.py: the flag rule, the checks on new
choices, merging, and the guarded write. No network, no database."""

import importlib.util
import pathlib
import sys

import pytest

_PATH = pathlib.Path(__file__).resolve().parents[1] / 'scripts' / 'regenerate_long_answer_distractors.py'
_spec = importlib.util.spec_from_file_location('regen_distractors', _PATH)
regen = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = regen  # dataclasses look the module up
_spec.loader.exec_module(regen)


def _row(choices, answer, **kw):
    return {'id': 'q1', 'test_id': 't1', 'question_text': 'Q?', 'choices': choices,
            'answer': answer, 'question_type_id': 2, **kw}


LONG = _row(['Red', 'The blue sky above the sea', 'Green', 'Pink'], 'The blue sky above the sea')


def test_flags_clearly_longest_answer():
    c = regen.flag(LONG, 2)
    assert c is not None
    assert c.answer_index == 1
    assert c.wrong == ['Red', 'Green', 'Pink']
    assert c.answer_len == 21  # spaces ignored


def test_does_not_flag_balanced_or_odd_rows():
    assert regen.flag(_row(['aaaa', 'bbbb', 'cccc', 'ddddd'], 'ddddd'), 2) is None  # gap < 2
    assert regen.flag(_row(['a', 'b'], 'zzz'), 2) is None  # answer not in choices
    assert regen.flag(_row(['xx', 'xx', 'yyyyyyyy'], 'xx'), 2) is None  # answer twice
    assert regen.flag(_row('not a list', 'x'), 2) is None


def test_punctuation_does_not_count():
    # "A." vs "B!!!!!": equal once punctuation is stripped.
    assert regen.flag(_row(['A.', 'B!!!!!!!!', 'C', 'D'], 'B!!!!!!!!'), 2) is None


def test_cjk_counts_characters():
    row = _row(['猫', '狗', '鱼', '一只很大的白色兔子'], '一只很大的白色兔子')
    assert regen.flag(row, 1).answer_len == 9


def test_merge_keeps_answer_slot():
    c = regen.flag(LONG, 2)
    assert regen.merge(c, ['x1', 'x2', 'x3']) == ['x1', 'The blue sky above the sea', 'x2', 'x3']


@pytest.mark.parametrize('ds, ok', [
    (['The grey clouds over the hill', 'A bright sun behind the town', 'The dark night over a lake'], True),
    (['Red', 'Green', 'Pink'], False),                                  # still clearly shorter
    (['The grey clouds over the hill'] * 3, False),                     # repeats
    (['The blue sky above the sea', 'A bright sun behind it', 'Dark night over lakes'], False),  # equals answer
    (['Two', 'three'], False),                                          # wrong count
    (['The grey clouds over the hill and the long quiet road home at night', 'A bright sun behind the town',
      'The dark night over a lake'], False),                            # inverted cue
])
def test_check(ds, ok):
    c = regen.flag(LONG, 2)
    assert (regen.check(c, ds) is None) is ok


class _Q:
    def __init__(self, db):
        self.db = db
        self.op = None

    def select(self, *_):
        self.op = 'select'
        return self

    def update(self, payload, returning=None):
        self.op = 'update'
        self.payload = payload
        return self

    def eq(self, *_):
        return self

    def limit(self, *_):
        return self

    def execute(self):
        if self.op == 'update':
            self.db.updates.append(self.payload)
            return type('R', (), {'data': []})()
        return type('R', (), {'data': self.db.rows})()


class _DB:
    def __init__(self, rows):
        self.rows = rows
        self.updates = []

    def table(self, _name):
        return _Q(self)


def test_write_one_guards_against_changed_rows():
    c = regen.flag(LONG, 2)
    new = regen.merge(c, ['a1', 'a2', 'a3'])

    db = _DB([{'choices': LONG['choices'], 'answer': LONG['answer']}])
    assert regen.write_one(db, c, new) == 'written'
    assert db.updates == [{'choices': new}]

    db = _DB([{'choices': ['changed'] * 4, 'answer': LONG['answer']}])
    assert regen.write_one(db, c, new).startswith('skipped')
    assert db.updates == []

    db = _DB([])
    assert regen.write_one(db, c, new).startswith('skipped')


def test_prompt_states_target_length_and_keeps_answer():
    c = regen.flag(LONG, 2)
    p = regen.build_prompt(c, 'Some passage.')
    assert 'CORRECT ANSWER: The blue sky above the sea' in p
    assert f'The correct answer has {c.answer_len}' in p
    assert 'English' in p and 'Some passage.' in p


def _fake_llm(monkeypatch, answers):
    import services.llm_service as llm
    calls = []

    def fake(prompt, **kw):
        calls.append(kw)
        return regen.DistractorSet(distractors=answers.pop(0))
    monkeypatch.setattr(llm, 'call_llm', fake)
    return calls


GOOD = ['The grey clouds over the hill', 'A bright sun behind the town', 'The dark night over a lake']


def test_regenerate_retries_then_accepts(monkeypatch):
    calls = _fake_llm(monkeypatch, [['Red', 'Green', 'Pink'], GOOD])
    c = regen.flag(LONG, 2)
    new, reasons = regen.regenerate(None, c, 'p', model='m', attempts=3,
                                    use_judge=False, type_codes={})
    assert new == regen.merge(c, GOOD)
    assert len(reasons) == 1 and 'longest' in reasons[0]
    assert all(kw['max_tokens'] == regen.MAX_TOKENS for kw in calls)


def test_judge_outage_fails_closed(monkeypatch):
    from services.exercise_generation.judges.base import JudgeUnavailable

    _fake_llm(monkeypatch, [GOOD, GOOD])

    def down(*a, **kw):
        raise JudgeUnavailable('402')
    monkeypatch.setattr(regen, 'judge', down)
    new, reasons = regen.regenerate(None, regen.flag(LONG, 2), 'p', model='m', attempts=3,
                                    use_judge=True, type_codes={})
    assert new is None and 'judge unavailable' in reasons[-1]


def test_judge_runs_in_fail_closed_mode(monkeypatch):
    import services.exercise_generation.judges.distractor_plausibility as dp
    from services.exercise_generation.judges.base import is_batch_mode
    seen = []

    def fake_judge(**kw):
        seen.append(is_batch_mode())
        return [type('O', (), {'verdict': 'accept', 'reason': ''})()] * len(kw['distractors'])
    monkeypatch.setattr(dp, 'judge_distractor_plausibility', fake_judge)
    assert regen.judge(None, regen.flag(LONG, 2), 'p', GOOD, {}) is None
    assert seen == [True]


def test_apply_refuses_no_judge(monkeypatch, capsys):
    import services.supabase_factory as sf
    monkeypatch.setattr(sf.SupabaseFactory, 'initialize', classmethod(lambda cls, *a, **k: None))
    monkeypatch.setattr(sf, 'get_supabase_admin', lambda: object())
    monkeypatch.setattr(regen, 'scan', lambda db, language_id=None: ([], 0, {}))
    assert regen.main(['--apply', '--limit', '5', '--no-judge']) == 2
    assert 'preview only' in capsys.readouterr().out
