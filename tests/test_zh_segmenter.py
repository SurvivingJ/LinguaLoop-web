"""services/vocabulary/zh_segmenter.py — jieba's guessed words are checked
against CC-CEDICT before they can become vocabulary (2026-11-12)."""

import pytest

jieba = pytest.importorskip('jieba')

from services.vocabulary import zh_segmenter as z  # noqa: E402


def words(text):
    return [w for w, _ in z.cut_with_tags(text)]


def test_fake_guess_is_split():
    # jieba alone yields 很多 / 人用 / 印刷术 …
    assert words('很多人用印刷术传播宗教。')[:4] == ['很多', '人', '用', '印刷术']


def test_reviewed_non_words_in_jiebas_dictionary_are_split():
    assert '会用' not in words('他们会用电脑。')
    assert '变好' not in words('天气变好了。')


def test_real_words_are_kept():
    assert '禁塑' in words('各国推行禁塑政策。')          # allow-list (not in CC-CEDICT)
    assert '共情' in words('我常听播客，培养共情能力。')  # CC-CEDICT
    assert '印刷术' in words('印刷术改变了世界。')         # jieba dictionary


def test_text_is_preserved():
    text = '老师会用蜡板和笔来教他们写字。风一吹，叶子就飞到地上。'
    assert ''.join(words(text)) == text


def test_word_lists_load():
    assert len(z.known_words()) > 100_000
    assert '人用' in z.forced_splits() and '禁塑' in z.known_words()


def test_chinese_processor_uses_the_checked_splitter():
    from services.vocabulary.processors.chinese import ChineseProcessor
    p = ChineseProcessor.__new__(ChineseProcessor)
    lemmas = [t.lemma for t in p.extract_lemma_tokens('很多人用印刷术传播宗教。')]
    assert '人用' not in lemmas and '人' in lemmas
    assert '人用' not in [lem for _, lem, _, _ in p.tokenize_full('很多人用印刷术。')]


def test_our_labels_correct_jiebas_tags_without_changing_the_split(monkeypatch):
    monkeypatch.setattr(z, 'pos_overrides', lambda: {'印刷术': 'v'})
    out = list(z.cut_with_tags('很多人用印刷术。'))
    assert ('印刷术', 'v') in out and ''.join(w for w, _ in out) == '很多人用印刷术。'


def test_override_file_has_only_multi_character_words():
    z.pos_overrides.cache_clear()
    ov = z.pos_overrides()
    assert ov and all(len(w) >= 2 for w in ov)
    assert ov.get('研发') == 'v'


def test_split_unlinked_makes_unlinked_compounds_clickable():
    senses = {'器官': 1, '移植': 2, '书桌': 3, '医疗': 4, '系统': 5, '只': 6, '来': 7, '说': 8, '蓝': 9}
    token_map = [['他看', 0], ['器官移植', 0], ['和', 0], ['书桌上', 0], ['，', 0], ['医疗系统', 0],
                 ['一只', 0], ['对我', 0], ['来说', 0], ['蓝蓝', 0], ['可以', 0], ['好', 42]]
    out, n = z.split_unlinked(token_map, lambda p: senses.get(p, 0))
    assert ''.join(s for s, _ in out) == ''.join(s for s, _ in token_map)
    assert ['器官', 1] in out and ['移植', 2] in out
    assert ['书桌', 3] in out and ['上', 0] in out          # 上 is not a content word
    assert ['医疗', 4] in out and ['系统', 5] in out        # jieba's best path, not 医疗系 / 统
    for kept in (['一只', 0], ['来说', 0], ['蓝蓝', 0], ['可以', 0], ['好', 42]):
        assert kept in out                                  # measure, particle, name, dictionary word, linked
    assert n == 3


def test_best_split_never_returns_the_word_itself():
    assert z._best_split('几星期') == ['几', '星期']
    assert z._best_split('换衣服') == ['换', '衣服']


def test_zuo_zai_is_two_words():
    """TASK-1374: 坐在 is 坐 + 在; as one entry it taught the meaning of 坐."""
    assert words('他坐在沙发上。')[:3] == ['他', '坐', '在']


def test_retire_script_only_takes_listed_words():
    from scripts import retire_zh_fake_words as r
    with pytest.raises(SystemExit):
        r.plan(None, {'印刷术'})


@pytest.mark.parametrize('phrase', [
    '时会', '每一件', '是从',                     # function words, determiner + number + measure
    '很慢', '太贵', '不难', '两条线', '几秒钟',   # adverb + adjective, number + measure + noun
    '看着', '试过',                               # verb + aspect particle
])
def test_grammar_phrases_are_not_words(phrase):
    assert z.is_grammar_phrase(phrase)
    assert phrase not in words(f'他说{phrase}，然后走了。')


@pytest.mark.parametrize('word', [
    '很快', '更好', '不敢', '更何况', '总会',      # reviewed fixed words
    '不错', '不同', '没关系', '太阳', '最近', '每天', '一起',
    '水资源', '可持续性', '规划者', '打哈欠',      # compounds CC-CEDICT does not list
    '三角翼', '五里河', '有时',
])
def test_real_words_are_not_grammar_phrases(word):
    assert not z.is_not_a_word(word)


def test_the_two_reported_fragments():
    assert words('洗涤时会脱落')[1:3] == ['时', '会']
    assert words('这不是我的书。')[:3] == ['这', '不', '是']
    # Not vocabulary to begin with, so left as jieba cuts it.
    assert '一个' in words('我有一个苹果。')


def test_retirement_leaves_learners_own_words_alone(monkeypatch):
    from scripts import retire_zh_fake_words as retire
    tables = {
        'word_upload_queue': [{'raw_word': ' 太贵 '}],
        'user_word_watchlist': [{'dim_word_senses': {'dim_vocabulary': {'lemma': '很慢'}}}],
    }

    class Query:
        def __init__(self, rows):
            self.rows = rows

        def select(self, *_a):
            return self
        eq = order = select

        def range(self, *_a):
            return self

        def execute(self):
            return type('R', (), {'data': self.rows})

    db = type('DB', (), {'table': lambda _self, name: Query(tables[name])})()
    assert retire.learners_words(db) == {'太贵', '很慢'}
