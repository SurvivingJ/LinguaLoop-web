"""
classifier_match / counter_match content-review fixes.

Each test builds a fake dictionary from pair *rows* (the shape the loader
reads) and runs it through the real indexing, so what is checked is the path
production takes: stable answer key, sense/lemma separation, distractors that
are really wrong, the never-distractor set, the container and collective
skips, and the fused counter readings. No network.
"""

from __future__ import annotations

import random

import pytest

from services.vocabulary_ladder import deterministic as det
from services.vocabulary_ladder.deterministic import dictionaries as dictmod

from tests.test_deterministic_generators import make_core, make_ctx

ZH, JA = 1, 3

# (id, form, reading, label, group_id, group_label, tier)
ZH_WORDS = [
    (1, '杯', 'bēi', 'cups', 8, 'containers', 1),
    (2, '瓶', 'píng', 'bottles', 8, 'containers', 2),
    (3, '碗', 'wǎn', 'bowls', 8, 'containers', 3),
    (4, '盘', 'pán', 'plates', 8, 'containers', 3),
    (10, '条', 'tiáo', 'long thin', 4, 'long_thin', 1),
    (11, '把', 'bǎ', 'handled', 4, 'long_thin', 1),
    (12, '支', 'zhī', 'stick-like', 4, 'long_thin', 3),
    (13, '根', 'gēn', 'rods', 4, 'long_thin', 3),
    (14, '道', 'dào', 'lines', 4, 'long_thin', 2),
    (20, '只', 'zhī', 'animals', 3, 'animals', 1),
    (21, '头', 'tóu', 'large animals', 3, 'animals', 2),
    (22, '匹', 'pǐ', 'horses', 3, 'animals', 2),
    (23, '群', 'qún', 'groups', 3, 'animals', 2),
    (30, '张', 'zhāng', 'flat', 5, 'flat', 1),
    (31, '面', 'miàn', 'surfaces', 5, 'flat', 3),
    (32, '块', 'kuài', 'pieces', 5, 'flat', 2),
    (40, '种', 'zhǒng', 'kinds', 13, 'abstract', 1),
    (41, '点', 'diǎn', 'bits', 1, 'general', 1),
    (42, '堆', 'duī', 'piles', 1, 'general', 2),
    (43, '打', 'dá', 'dozens', 1, 'general', 2),
    (44, '本', 'běn', 'bound', 6, 'bound', 1),
    (45, '串', 'chuàn', 'strings', 12, 'plants', 3),
    (46, '瓣', 'bàn', 'segments', 12, 'plants', 4),
    (99, '个', 'gè', 'general', 1, 'general', 1),
]

JA_WORDS = [
    (1, '本', 'ほん', 'long', 4, 'long_thin', 1, {'1': 'いっぽん', '3': 'さんぼん'}),
    (2, '枚', 'まい', 'flat', 5, 'flat_thin', 1, None),
    (3, '匹', 'ひき', 'animals', 3, 'animals', 1, {'1': 'いっぴき'}),
    (4, '台', 'だい', 'machines', 7, 'machines', 1, None),
    (5, '皿', 'さら', 'plates', 13, 'food_portions', 3, {'1': 'ひとさら'}),
    (6, '切れ', 'きれ', 'slices', 13, 'food_portions', 3, {'1': 'ひときれ'}),
    (7, '人前', 'にんまえ', 'servings', 13, 'food_portions', 4, None),
    (8, '玉', 'たま', 'balls', 13, 'food_portions', 5, {'1': 'ひとたま'}),
    (9, '杯', 'はい', 'cupfuls', 8, 'vessels', 1, {'1': 'いっぱい'}),
    (10, '缶', 'かん', 'cans', 8, 'vessels', 3, None),
    (11, '瓶', 'びん', 'bottles', 8, 'vessels', 3, None),
    (12, '袋', 'ふくろ', 'bags', 8, 'vessels', 4, None),
    (13, '点', 'てん', 'items', 10, 'clothing', 3, None),
    (14, '着', 'ちゃく', 'garments', 10, 'clothing', 2, None),
    (15, '足', 'そく', 'footwear', 10, 'clothing', 2, None),
    (16, '枝', 'し', 'sprays', 10, 'clothing', 5, None),
    (17, '頭', 'とう', 'large animals', 3, 'animals', 2, None),
    (18, '羽', 'わ', 'birds', 3, 'animals', 2, None),
    (19, '尾', 'び', 'fish', 3, 'animals', 4, None),
    (90, 'つ', 'つ', 'general', 1, 'general', 1, {'1': 'ひとつ'}),
]


@pytest.fixture(autouse=True)
def clean_cache():
    dictmod.reset_cache()
    yield
    dictmod.reset_cache()


def pair(lemma, word_id, *, sense=None, primary=False, freq=None, row_id=0):
    return {
        'id': row_id, 'lemma_text': lemma, 'noun_sense_id': sense,
        'word_id': word_id, 'is_primary': primary, 'frequency_score': freq,
    }


def build_index(kind, language_id, words, rows):
    index = dictmod.MeasureIndex(kind=kind, language_id=language_id)
    for w in words:
        wid, form, reading, label, gid, glabel, tier, *rest = w
        index.words[wid] = dictmod.MeasureWord(
            id=wid, form=form, reading=reading, semantic_label=label,
            group_id=gid, group_label=glabel, difficulty_tier=tier,
            numeral_readings=dictmod._numeral_readings(rest[0] if rest else None),
        )
        index.by_group.setdefault(gid, []).append(wid)
    dictmod._index_pairs(index, rows, 'word_id')
    dictmod._cache[(kind, language_id)] = index
    return index


def zh_ctx(lemma, sense_id=1, variant=0):
    return make_ctx(db=object(), language_id=ZH, lemma=lemma, sense_id=sense_id,
                    variant=variant, core=make_core(pronunciation='x'),
                    pronunciation='x')


def ja_ctx(lemma, sense_id=1):
    return make_ctx(db=object(), language_id=JA, lemma=lemma, sense_id=sense_id,
                    core=make_core(pronunciation='x'), pronunciation='x')


def generate(ctx, type_code):
    return det.generate(ctx, type_codes={type_code})


# ---------------------------------------------------------------------------
# 1. Stable answer key
# ---------------------------------------------------------------------------

def test_key_is_ordered_by_primary_then_frequency_then_id():
    rows = [
        pair('鱼', 21, primary=True, freq=None, row_id=1),   # primary, no freq
        pair('鱼', 20, primary=True, freq=0.9, row_id=7),    # primary, highest
        pair('鱼', 22, primary=True, freq=0.5, row_id=3),
        pair('鱼', 30, primary=False, freq=1.0, row_id=2),   # not primary
    ]
    for ordering in (rows, list(reversed(rows))):
        dictmod.reset_cache()
        index = build_index('classifier', ZH, ZH_WORDS, ordering)
        assert [w.form for w in index.answers_for('鱼', 1)] == ['只', '匹', '头', '张']


def test_equal_primary_and_frequency_falls_back_to_row_id():
    rows = [pair('马', 22, primary=True, freq=0.5, row_id=9),
            pair('马', 20, primary=True, freq=0.5, row_id=4)]
    index = build_index('classifier', ZH, ZH_WORDS, rows)
    assert index.answers_for('马', 1)[0].form == '只'


def test_loader_orders_the_query_and_reads_numeral_readings():
    class Query:
        def __init__(self, log, data):
            self.log, self.data = log, data

        def select(self, cols):
            self.log.append(('select', cols))
            return self

        def eq(self, *a):
            return self

        def order(self, col, desc=False, **k):
            self.log.append(('order', col, desc))
            return self

        def range(self, a, b):
            return self

        def execute(self):
            return type('R', (), {'data': self.data})()

    class DB:
        def __init__(self):
            self.log = []

        def table(self, name):
            data = {
                'dim_counter_distractor_groups': [{'id': 4, 'label': 'long_thin'}],
                'dim_counters': [{
                    'id': 1, 'counter': '本', 'reading': 'ほん',
                    'semantic_label': 'long', 'distractor_group_id': 4,
                    'difficulty_tier': 1,
                    'numeral_readings': {'1': 'いっぽん', '3': 'さんぼん'},
                }],
                'dim_counter_noun_pairs': [{
                    'id': 5, 'lemma_text': '鉛筆', 'noun_sense_id': None,
                    'counter_id': 1, 'is_primary': True, 'frequency_score': None,
                }],
            }[name]
            self.log.append(('table', name))
            return Query(self.log, data)

    db = DB()
    index = dictmod.get_index(db, 'counter', JA)
    assert index.is_loaded
    assert index.words[1].numeral_readings == {'1': 'いっぽん', '3': 'さんぼん'}
    assert any('numeral_readings' in e[1] for e in db.log if e[0] == 'select')
    orders = [e[1:] for e in db.log if e[0] == 'order']
    assert orders == [('is_primary', True),
                      ('frequency_score.desc.nullslast', False),
                      ('id', False)]


# ---------------------------------------------------------------------------
# 2. Sense rows stay with their sense
# ---------------------------------------------------------------------------

def test_sense_rows_are_not_filed_under_the_lemma():
    rows = [pair('面', 3, sense=501, primary=True, row_id=1)]   # noodles → 碗
    index = build_index('classifier', ZH, ZH_WORDS, rows)
    assert '面' not in index.by_lemma
    assert index.answers_for('面', 501)[0].form == '碗'
    assert index.answers_for('面', 502) == []     # 面 "face" gets no 碗


def test_another_senses_pair_does_not_build_an_item():
    rows = [pair('面', 3, sense=501, primary=True, row_id=1)]
    build_index('classifier', ZH, ZH_WORDS, rows)
    items, skips = generate(zh_ctx('面', sense_id=502), 'classifier_match')
    assert items == []
    assert any('not in the classifier dictionary' in s.reason for s in skips)


# ---------------------------------------------------------------------------
# 3. Sense rows first, lemma rows still accepted
# ---------------------------------------------------------------------------

def test_accepted_answers_are_sense_rows_then_lemma_rows_deduplicated():
    rows = [
        pair('鱼', 20, primary=True, row_id=1),            # lemma-level 只
        pair('鱼', 10, sense=7, primary=True, row_id=2),   # sense 条
        pair('鱼', 20, sense=7, row_id=3),                 # sense 只 (dup)
        pair('鱼', 99, row_id=4),                          # 个 (generic)
    ]
    build_index('classifier', ZH, ZH_WORDS, rows)
    items, skips = generate(zh_ctx('鱼', sense_id=7), 'classifier_match')
    assert len(items) == 1, skips
    content = items[0].content
    assert content['correct_answer'] == '条'
    assert content['accepted_answers'] == ['条', '只']
    assert '只' not in content['options']


# ---------------------------------------------------------------------------
# 4. A distractor is never a measure word paired with the noun anywhere
# ---------------------------------------------------------------------------

def test_distractors_exclude_every_pair_of_the_lemma():
    rows = [
        pair('鱼', 10, sense=7, primary=True, row_id=1),   # 条 for this sense
        pair('鱼', 11, sense=8, primary=True, row_id=2),   # 把 for another sense
        pair('鱼', 12, sense=9, row_id=3),                 # 支 for a third
    ]
    build_index('classifier', ZH, ZH_WORDS, rows)
    for variant in range(10):
        items, skips = generate(zh_ctx('鱼', sense_id=7, variant=variant),
                                'classifier_match')
        assert len(items) == 1, skips
        wrong = set(items[0].content['options']) - {'条'}
        assert not wrong & {'把', '支'}


def test_distractors_for_stays_backward_compatible_without_lemma():
    index = build_index('classifier', ZH, ZH_WORDS,
                        [pair('鱼', 10, primary=True, row_id=1)])
    picked = index.distractors_for(index.answers_for('鱼'), 3, random.Random(0))
    assert len(picked) == 3 and '条' not in {w.form for w in picked}


# ---------------------------------------------------------------------------
# 5. Near-universal measure words are never distractors
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('seed', range(25))
def test_never_distractor_forms_stay_out_of_group_pool_and_padding(seed):
    index = build_index('classifier', ZH, ZH_WORDS,
                        [pair('狗', 20, primary=True, row_id=1),
                         pair('书', 44, primary=True, row_id=2)])
    # 只's group (animals) holds 群; 本's group is thin, so it is padded.
    for lemma in ('狗', '书'):
        picked = index.distractors_for(index.answers_for(lemma), 3,
                                       random.Random(seed), lemma=lemma)
        forms = {w.form for w in picked}
        assert not forms & dictmod.NEVER_DISTRACTOR['classifier'], forms
        assert '个' not in forms


def test_counter_never_offers_ten_as_a_distractor():
    index = build_index('counter', JA, JA_WORDS,
                        [pair('スーツ', 14, primary=True, row_id=1)])
    for seed in range(25):
        picked = index.distractors_for(index.answers_for('スーツ'), 3,
                                       random.Random(seed), lemma='スーツ')
        assert '点' not in {w.form for w in picked}


# ---------------------------------------------------------------------------
# 6. Container keys are skipped
# ---------------------------------------------------------------------------

def test_container_key_is_skipped_for_classifiers():
    build_index('classifier', ZH, ZH_WORDS, [pair('咖啡', 1, primary=True, row_id=1)])
    items, skips = generate(zh_ctx('咖啡'), 'classifier_match')
    assert items == []
    assert any('container' in s.reason for s in skips)


def test_container_key_is_skipped_for_counters():
    build_index('counter', JA, JA_WORDS, [pair('コーヒー', 9, primary=True, row_id=1)])
    items, skips = generate(ja_ctx('コーヒー'), 'counter_match')
    assert items == []
    assert any('container' in s.reason for s in skips)


def test_container_as_secondary_answer_does_not_skip():
    rows = [pair('汤', 32, primary=True, row_id=1), pair('汤', 3, row_id=2)]
    build_index('classifier', ZH, ZH_WORDS, rows)
    items, skips = generate(zh_ctx('汤'), 'classifier_match')
    assert len(items) == 1, skips
    assert items[0].content['correct_answer'] == '块'


# ---------------------------------------------------------------------------
# 7. Collective / part keys are skipped
# ---------------------------------------------------------------------------

def test_noun_with_only_collective_measures_is_skipped():
    rows = [pair('葡萄', 45, primary=True, row_id=1),
            pair('葡萄', 99, row_id=2)]          # 个 is ignored
    build_index('classifier', ZH, ZH_WORDS, rows)
    items, skips = generate(zh_ctx('葡萄'), 'classifier_match')
    assert items == []
    assert any('collective' in s.reason for s in skips)


def test_noun_with_only_a_vague_measure_is_skipped():
    # 粮食 and 纤维 take only 种 ("a kind of"), which fits nearly any noun.
    build_index('classifier', ZH, ZH_WORDS, [pair('粮食', 40, primary=True, row_id=1)])
    items, skips = generate(zh_ctx('粮食'), 'classifier_match')
    assert items == []
    assert any('collective' in s.reason for s in skips)


def test_collective_alongside_an_individual_measure_still_builds():
    rows = [pair('羊', 23, primary=True, row_id=1), pair('羊', 20, row_id=2)]
    build_index('classifier', ZH, ZH_WORDS, rows)
    items, skips = generate(zh_ctx('羊'), 'classifier_match')
    assert len(items) == 1, skips
    assert set(items[0].content['accepted_answers']) == {'群', '只'}


# ---------------------------------------------------------------------------
# 8. Counter readings fuse with the numeral
# ---------------------------------------------------------------------------

def test_counter_item_carries_fused_readings():
    build_index('counter', JA, JA_WORDS, [pair('鉛筆', 1, primary=True, row_id=1)])
    items, skips = generate(ja_ctx('鉛筆'), 'counter_match')
    assert len(items) == 1, skips
    content = items[0].content
    assert content['schema_version'] == 2
    assert content['stem_reading'] == 'いっぽん'
    readings = content['option_numeral_readings']
    assert set(readings) == set(content['options'])
    assert readings['本'] == 'いっぽん'


def test_counter_reading_falls_back_to_ichi_plus_reading():
    build_index('counter', JA, JA_WORDS, [pair('お好み焼き', 7, primary=True, row_id=1)])
    items, skips = generate(ja_ctx('お好み焼き'), 'counter_match')
    assert len(items) == 1, skips
    content = items[0].content
    assert content['stem_reading'] == 'いちにんまえ'
    assert content['option_numeral_readings']['皿'] == 'ひとさら'


def test_numeral_reading_helper():
    word = dictmod.MeasureWord(
        id=1, form='台', reading='だい', semantic_label='', group_id=None,
        group_label='', difficulty_tier=1)
    assert word.numeral_reading('1') == 'いちだい'
    assert word.numeral_reading('3') == ''
    assert hash(word) == hash(dictmod.MeasureWord(
        id=1, form='台', reading='だい', semantic_label='', group_id=None,
        group_label='', difficulty_tier=1, numeral_readings={'1': 'x'}))
