"""The level test's service and routes (ADR-095): the word list names the level, SQL does the questions and
counts (tests/test_calibration_level_sql.py), Python turns the counts into what the page shows."""
import pytest

from services import calibration_level as lv
from services.vocabulary import word_lists

USER = '11111111-1111-1111-1111-111111111111'
ZH = 1


def _list():
    entries = ((1, '学', 'xué', 10, 'exact'), (1, '校', 'xiào', 11, 'exact'), (1, '您们', None, None, None),
               (2, '昨天', 'zuó tiān', 20, 'exact'))
    return word_lists.WordList(list_code='hsk30_2025', version=1, language_id=ZH, name='HSK 3.0', edition='2025',
                               is_official=True, level_codes=('1', '2'), attribution='source', allow_export=False,
                               built_at='2026-12-22', entries=entries)


class _Store:
    def latest(self, code):
        assert code == 'hsk30_2025'
        return _list()


@pytest.fixture
def rpcs(monkeypatch):
    """The SQL functions, answered from ``rpcs.replies`` and logged in ``rpcs.calls``."""
    class Rpcs:
        calls: list = []
        replies: dict = {}

    Rpcs.calls, Rpcs.replies = [], {}

    def rpc(name, params):
        Rpcs.calls.append((name, params))
        return Rpcs.replies.get(name)

    monkeypatch.setattr(lv, '_rpc', rpc)
    monkeypatch.setattr(lv, '_session', lambda *a: {'id': 's1'})
    monkeypatch.setattr(lv.calibration_placement, 'definition_language_for', lambda lang, preferred: 2)
    word_lists.set_default_store(_Store())
    yield Rpcs
    word_lists.set_default_store(None)


# ---------------------------------------------------------------- the estimate

def test_a_finished_level_is_counted_not_projected():
    # 100 asked of 100: 70 right, 21 wrong picks (7 lucky guesses expected), 9 don't know
    out = lv.measure(100, 100, 70, 9)
    assert (out['wrong'], out['known'], out['margin']) == (21, 63, 0)


def test_a_part_done_level_is_projected_with_a_margin():
    out = lv.measure(1000, 100, 70, 9)
    assert out['known'] == 630 and 60 < out['margin'] < 120
    # more answers narrow it
    assert lv.measure(1000, 500, 350, 45)['margin'] < out['margin']


def test_too_few_answers_give_no_estimate():
    assert lv.measure(1000, 19, 19, 0)['known'] is None
    assert lv.measure(1000, 0, 0, 0)['known'] is None
    # a level smaller than the minimum is still counted once every word is asked
    assert lv.measure(5, 5, 5, 0)['known'] == 5


def test_guessing_alone_counts_as_nothing_known():
    assert lv.measure(100, 100, 25, 0)['known'] == 0


# ---------------------------------------------------------------- service

def test_overview_has_a_row_per_level_with_the_words_it_cannot_ask(rpcs):
    rpcs.replies['calibration_level_summary'] = [
        {'level_idx': 1, 'words': 2, 'm_can': 2, 'm_asked': 2, 'm_right': 1, 'm_idk': 1, 'r_can': 1,
         'r_asked': 1, 'r_right': 0, 'r_idk': 0, 'r_tone': 1, 'both': 0, 'tested': 2, 'left': 0,
         'missed': 2, 'none': 0}]
    out = lv.overview(USER, ZH, 2)
    one, two = out['levels']
    assert (one['code'], one['total'], one['not_in_dictionary'], one['words']) == ('1', 3, 1, 2)
    assert one['meaning']['known'] == 1 and one['reading']['tone_only'] == 1
    assert (two['total'], two['words'], two['reading']) == (1, 0, None)
    params = dict(rpcs.calls)['calibration_level_summary']
    assert params['p_vocab_ids'] == [10, 11, 20] and params['p_level_idx'] == [1, 1, 2]


def test_next_asks_among_the_words_of_the_level(rpcs):
    rpcs.replies['calibration_level_next'] = {'item': {'response_id': 1, 'kind': 'meaning', 'lemma': '学'}}
    out = lv.next_item(USER, ZH, 2, '1')
    assert out['item']['response_id'] == 1 and out['since'] is None and not out['exhausted']
    params = dict(rpcs.calls)['calibration_level_next']
    assert params['p_vocab_ids'] == [10, 11] and params['p_since'] is None


def test_a_second_round_keeps_its_start(rpcs):
    first = lv.next_item(USER, ZH, 2, '1', scope='missed')
    again = lv.next_item(USER, ZH, 2, '1', scope='missed', since=first['since'])
    assert first['since'] and again['since'] == first['since']
    assert [p['p_since'] for _, p in rpcs.calls] == [first['since'], first['since']]


@pytest.mark.parametrize('kwargs', [dict(level_code='9'), dict(level_code='1', scope='all'),
                                    dict(level_code='1', scope='missed', since='yesterday'),
                                    dict(level_code='1', scope='missed', since='2026-01-01T00:00:00')])
def test_next_refuses_what_it_does_not_understand(rpcs, kwargs):
    with pytest.raises(lv.LevelError) as e:
        lv.next_item(USER, ZH, 2, **kwargs)
    assert e.value.status == 400 and not rpcs.calls


def test_a_language_without_a_list_is_404():
    with pytest.raises(lv.LevelError) as e:
        lv.word_list_for(2)
    assert e.value.status == 404


# ---------------------------------------------------------------- routes

def test_routes(client, auth_headers, rpcs):
    rpcs.replies['calibration_level_summary'] = []
    rpcs.replies['calibration_level_next'] = {'exhausted': True}
    r = client.get('/api/calibration/level/overview?word_language_id=1&definition_language_id=2',
                   headers=auth_headers)
    assert r.status_code == 200 and [x['code'] for x in r.get_json()['levels']] == ['1', '2']
    r = client.post('/api/calibration/level/next', headers=auth_headers,
                    json={'word_language_id': 1, 'level': '2'})
    assert r.status_code == 200 and r.get_json()['exhausted'] is True

    assert client.get('/api/calibration/level/overview?word_language_id=2', headers=auth_headers).status_code == 404
    for body in ({}, {'word_language_id': 1}, {'word_language_id': 1, 'level': '7'}):
        assert client.post('/api/calibration/level/next', json=body, headers=auth_headers).status_code == 400
    for body in ({}, {'session_id': 's1'}, {'session_id': 's1', 'response_id': 1, 'position': 4}):
        assert client.post('/api/calibration/level/answer', json=body, headers=auth_headers).status_code == 400
    r = client.get('/api/calibration/level/missed?word_language_id=1&level=1&limit=500', headers=auth_headers)
    assert r.status_code == 400
    assert client.post('/api/calibration/level/next', json={}).status_code == 401
