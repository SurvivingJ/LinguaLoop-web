"""scripts/write_explanations_headless.py: the checks between writing and upload."""
import pytest

from scripts import write_explanations_headless as w
from services import exercise_explanations as xe
from services import explanation_files as xf


def _item(eid='e1', sense=7):
    return {'id': eid, 'language_id': 1, 'sense_id': sense, 'type': xe.SPOT, 'content_version': 3,
            'content': {}, 'corrected': '他很忙。',
            'units': [{'text': '他忙很。', 'is_correct': False}, {'text': '我很忙。', 'is_correct': True}]}


def _entries():
    return [{'text': '他忙很。', 'is_correct': False, 'meaning': 'He busy very.',
             'explanation': '“很” goes before the adjective.', 'correction': '他很忙。'},
            {'text': '我很忙。', 'is_correct': True, 'meaning': 'I am busy.',
             'explanation': '“很” links the subject to the adjective.', 'correction': None}]


def test_clean_text_has_no_problems():
    assert w.find_problems(_item(), _entries()) == []


@pytest.mark.parametrize('index, field, text', [
    (0, 'explanation', ''),
    (0, 'explanation', 'Wrong: the adverb is misplaced.'),
    (1, 'explanation', 'As in sentence 1, the adverb comes first.'),
    (1, 'explanation', "The teacher's note says so."),
    (1, 'explanation', '“很 comes first.'),
    (1, 'explanation', '副词放在形容词前面。'),
    (1, 'meaning', 'I am busy です.'),
    (0, 'correction', ''),
    (0, 'correction', '他忙很。'),
    (1, 'correction', '我很忙。'),
])
def test_problems_are_found(index, field, text):
    entries = _entries()
    entries[index][field] = text
    assert [(p['sentence'], p['field']) for p in w.find_problems(_item(), entries)] == [(index + 1, field)]


def test_fixes_go_only_where_they_may():
    entries = _entries()
    used = w.apply_fixes(entries, [
        {'sentence': 1, 'field': 'explanation', 'severity': 'major', 'fix': 'Put "很" first.'},
        {'sentence': 2, 'field': 'meaning', 'severity': 'minor', 'fix': 'I am very busy.'},
        {'sentence': 2, 'field': 'correction', 'severity': 'major', 'fix': '我忙。'},
        {'sentence': 2, 'field': 'exercise', 'severity': 'major', 'fix': 'x'},
        {'sentence': 9, 'field': 'meaning', 'severity': 'major', 'fix': 'x'},
    ], 1, majors_only=True)
    assert used == 1
    assert entries[0]['explanation'] == 'Put “很” first.'
    assert entries[1]['meaning'] == 'I am busy.' and entries[1]['correction'] is None


def test_checked_again_after_a_fix(monkeypatch):
    answers = [[{'sentence': 1, 'field': 'correction', 'severity': 'major', 'fix': '他很忙呢。'}],
               [{'sentence': 1, 'field': 'meaning', 'severity': 'minor', 'fix': 'x'}]]
    monkeypatch.setattr(w, 'review', lambda *a: answers.pop(0))
    out = w.check_until_clean(_item(), _entries())
    assert out['status'] == 'ok' and len(out['rounds']) == 2
    assert out['entries'][0]['correction'] == '他很忙呢。'
    assert out['entries'][0]['meaning'] == 'He busy very.'


def test_never_clean_is_stuck(monkeypatch):
    monkeypatch.setattr(w, 'review', lambda *a: [
        {'sentence': 1, 'field': 'meaning', 'severity': 'major', 'fix': 'still wrong'}])
    assert w.check_until_clean(_item(), _entries())['status'] == 'stuck'


def test_a_word_is_uploaded_whole_or_not_at_all():
    items = [_item('a'), _item('b'), _item('c', sense=8)]
    ok = {'status': 'ok', 'entries': _entries()}
    results = {'a': ok, 'b': ok, 'c': ok}
    right, wrong = {'answer': [1]}, {'answer': [1, 2]}
    ready, blocked = w.ready_senses(items, results, {'a': right, 'b': wrong, 'c': right}, {}, {})
    assert list(ready) == [(1, 8, 'p')] and list(blocked) == [(1, 7, 'p')]
    ready, blocked = w.ready_senses(items, results, {'a': right, 'b': wrong, 'c': right},
                                    {'c': 'bad item'}, {'b': 'looked at'})
    assert list(ready) == [(1, 7, 'p')] and list(blocked) == [(1, 8, 'p')]
    body = ready[(1, 7, 'p')]
    doc = xf.decode(xf.encode(1, 7, 2, xe.PROMPT_VERSION, body))
    entry = doc['exercises']['a']
    assert xe._aligned(entry['payload'], items[0]['units'], xe.SPOT) is not None
