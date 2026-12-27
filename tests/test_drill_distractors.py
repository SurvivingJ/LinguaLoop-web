"""Wrong options of the new-word drill (services/drill_distractors.py): similar words,
never one that could also be right."""

import pytest

from services import drill_distractors as dd
from services import prestudy

EN, ZH, JA = 2, 1, 3


def _c(lemma, gloss, pos='noun', **k):
    return dd.Candidate(lemma, gloss, pos, k.pop('freq', 4.0), **k)


WORD = _c('连接', 'to connect; to join two things together', 'verb', own_def='使事物互相衔接。')


@pytest.mark.parametrize('other', [
    _c('相连', 'to link; to connect', 'verb'),                        # shared gloss
    _c('连接器', 'a plug', 'noun'),                                   # one word inside the other
    _c('衔接', 'to dovetail', 'verb'),                                # named by the definition
    _c('合并', 'to merge — connecting things into one', 'verb'),       # explained with the word's gloss
    _c('串联', 'to string together', 'verb', similarity=0.8),         # interchangeable
    _c('断开', '', 'verb'),                                           # nothing to show
])
def test_a_word_that_could_also_be_right_is_never_an_option(other):
    assert dd.also_right(WORD, other)
    assert dd.choose(WORD, [other], [other], [other]) == []


def test_an_unmeasured_word_sharing_a_telling_word_is_doubted():
    word = _c('例如', 'for instance; used to introduce a specific example', 'conjunction')
    assert dd.also_right(word, _c('比如', 'for example; used to give an example', 'conjunction'))
    assert not dd.also_right(_c('市场', 'market; a place where people trade'),
                             _c('市民', 'citizen; someone who has a place in a city'))


def test_same_japanese_reading_is_not_an_option():
    fast = _c('速い', 'fast; quick', 'adj', reading='はやい')
    assert dd.also_right(fast, _c('早い', 'early', 'adj', reading='はやい'))


def test_related_words_come_first_then_lookalikes_then_level():
    related = [_c('活力', 'vitality', 'noun', similarity=0.6), _c('分开', 'to separate', 'verb', similarity=0.6)]
    dictionary = [_c('直接', 'to go straight', 'verb'), _c('吃', 'to eat', 'verb'),
                  _c('宇宙', 'to orbit', 'verb', freq=1.0)]
    out = [o['lemma'] for o in dd.choose(WORD, related, dictionary, [])]
    assert out == ['分开', '直接', '吃', '宇宙', '活力']     # another part of speech only at the end


def test_an_infinitive_is_asked_among_infinitives():
    dictionary = [_c(f'甲{i}', f'thing number {i}', 'verb') for i in range(9)] \
        + [_c(f'乙{i}', f'to act {i}', 'verb', freq=2.0) for i in range(9)]
    assert all(o['def'].startswith('to ') for o in dd.choose(WORD, [], dictionary, []))


def test_a_word_without_a_learner_language_gloss_gets_study_language_options():
    def sense(lemma, own, en=None):
        g = {str(ZH): {'def': own}}
        if en:
            g[str(EN)] = {'def': en}
        return {'lemma': lemma, 'pos': 'n', 'freq': 3.0, 'glosses': g}
    senses = {1: sense('差评', '不好的评价。')}
    related = {1: [(sense('满意度', '感到称心的程度。', 'satisfaction level'), 0.5)]}
    assert dd.for_block(None, ZH, None, senses, related)[1] == [{'lemma': '满意度', 'def': '感到称心的程度。'}]


class _DB:
    """Counts reads; the cache table has one row per word."""

    def __init__(self):
        self.calls = []

    def table(self, name):
        self.calls.append(name)
        return self

    def select(self, *_a):
        return self

    def eq(self, *_a):
        return self

    def in_(self, _col, ids):
        self.ids = ids
        return self

    def execute(self):
        rows = [{'anchor_sense_id': i, 'sense_ids': [i + 1000, i + 2000], 'similarities': [0.6, 0.5]}
                for i in self.ids]
        return type('R', (), {'data': rows})()


def test_related_words_are_read_in_one_go(monkeypatch):
    reads = []

    def load(_db, ids, _gloss):
        reads.append(ids)
        return {str(i): {'lemma': f'w{i}', 'pos': 'noun', 'glosses': {str(EN): {'def': f'g{i}'}}} for i in ids}
    monkeypatch.setattr(prestudy, '_load_senses', load)
    db = _DB()
    out = dd.load_related(db, list(range(40)), EN)
    assert db.calls == ['calibration_distractor_cache'] and len(reads) == 1 and len(reads[0]) == 80
    assert [s['lemma'] for s, _ in out[3]] == ['w1003', 'w2003']


def test_a_failed_read_leaves_the_drill_usable():
    class Broken:
        def table(self, _n):
            raise RuntimeError('down')
    assert dd.load_related(Broken(), [1], EN) == {}
