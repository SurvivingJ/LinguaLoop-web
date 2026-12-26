"""Readings that depend on the neighbouring words (services/pinyin_reading_rules)."""

import pytest

from services.pinyin_service import process_passage, resolve_polyphones_llm


@pytest.mark.parametrize('text,char,expected', [
    ('他跑得很快。', '得', 'de5'), ('你得先学会观察。', '得', 'dei3'),
    ('她变得很高。', '得', 'de5'), ('他得到了帮助。', '得', 'de2'),
    ('这件事成为传统。', '为', 'wei2'), ('他为了家人工作。', '为', 'wei4'),
    ('公司把废料转化为燃料。', '为', 'wei2'), ('我愿意为你等。', '为', 'wei4'),
    ('我喜欢这只小猫。', '只', 'zhi1'), ('我只喜欢茶。', '只', 'zhi3'),
    ('这条路很长。', '长', 'chang2'), ('树长得很快。', '长', 'zhang3'),
    ('农民种庄稼。', '种', 'zhong4'), ('这种花很美。', '种', 'zhong3'),
    ('这种认知重构很常见。', '重', 'chong2'), ('这本书很重。', '重', 'zhong4'),
    ('她会弹吉他。', '弹', 'tan2'), ('树叶很干。', '干', 'gan1'),
    ('老师教我们唱歌。', '教', 'jiao1'), ('我们做这一行。', '行', 'hang2'),
    ('他量身高。', '量', 'liang2'), ('每个月要还钱。', '还', 'huan2'),
    ('他还完全不懂。', '还', 'hai2'),
    ('弹幕很多。', '弹', 'dan4'), ('订单量上升了。', '量', 'liang4'),
    ('这是酸种面包。', '种', 'zhong3'), ('他占得先机。', '得', 'de2'),
    ('他需要为家庭工作。', '为', 'wei4'), ('他播得太密。', '得', 'de5'),
    ('他干了十年。', '干', 'gan4'), ('等了很长时间。', '长', 'chang2'),
    ('手上长了茧子。', '长', 'zhang3'), ('时间长了就好。', '长', 'chang2'),
    ('有人分不清干湿界限。', '干', 'gan1'), ('他吹干了头发。', '干', 'gan1'),
    ('及时的干预很重要。', '干', 'gan1'), ('他是公司的骨干。', '干', 'gan4'),
    ('衣服很快就干了。', '干', 'gan1'), ('总是有活就干。', '干', 'gan4'),
    ('河水干了，鱼都死了。', '干', 'gan1'), ('他们干得很好。', '干', 'gan4'),
    ('大家各得其所。', '得', 'de2'), ('他重重地摔倒。', '重', 'zhong4'),
    ('平均数只告诉我们一部分。', '只', 'zhi3'), ('庄稼长不好。', '长', 'zhang3'),
])
def test_reading(text, char, expected):
    token = next(t for t in process_passage(text) if t['char'] == char)
    assert f"{token['pinyin_text']}{token['base_tone']}" == expected


def _review(monkeypatch, text, answer):
    monkeypatch.setattr('services.llm_service.call_llm', answer)
    return resolve_polyphones_llm(process_passage(text))


def test_review_takes_the_answer_and_redoes_sandhi(monkeypatch):
    tokens = _review(monkeypatch, '我为你好。', lambda *a, **k: {'readings': {'1': 'wei2'}})
    token = next(t for t in tokens if t['char'] == '为')
    assert (token['base_tone'], token['requires_review']) == (2, False)


@pytest.mark.parametrize('result', [{'readings': {'1': 'bao3'}}, {'readings': {}}, {}])
def test_review_keeps_rule_reading_on_a_bad_answer(monkeypatch, result):
    tokens = _review(monkeypatch, '他为家人工作。', lambda *a, **k: result)
    token = next(t for t in tokens if t['char'] == '为')
    assert (token['base_tone'], token['requires_review']) == (4, True)


def test_settled_words_are_not_flagged():
    assert not any(t['requires_review'] for t in process_passage('因为他得到了帮助。'))
