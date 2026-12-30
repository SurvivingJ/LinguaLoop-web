"""The Korean conjugation rules, pinned on the stems learners and spelling rules get
wrong, and the stored conjugation files against them."""
import importlib.util
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location('korean_conjugator', os.path.join(ROOT, 'scripts', 'korean_conjugator.py'))
kc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kc)


@pytest.mark.parametrize('word, pos, form, want', [
    ('가다', 'verb', 'polite', '가요'), ('마시다', 'verb', 'polite', '마셔요'), ('배우다', 'verb', 'past_polite', '배웠어요'),
    ('되다', 'verb', 'past_polite', '됐어요'), ('공부하다', 'verb', 'polite', '공부해요'),
    ('춥다', 'adjective', 'polite', '추워요'), ('돕다', 'verb', 'polite', '도와요'), ('돕다', 'verb', 'if', '도우면'),
    ('입다', 'verb', 'polite', '입어요'), ('듣다', 'verb', 'if', '들으면'), ('닫다', 'verb', 'polite', '닫아요'),
    ('낫다', 'verb', 'past_polite', '나았어요'), ('웃다', 'verb', 'polite', '웃어요'),
    ('모르다', 'verb', 'polite', '몰라요'), ('따르다', 'verb', 'polite', '따라요'), ('들르다', 'verb', 'polite', '들러요'),
    ('푸르다', 'adjective', 'polite', '푸르러요'), ('쓰다', 'verb', 'polite', '써요'), ('바쁘다', 'adjective', 'so', '바빠서'),
    ('살다', 'verb', 'formal', '삽니다'), ('만들다', 'verb', 'if', '만들면'), ('만들다', 'verb', 'noun_form', '만듦'),
    ('알다', 'verb', 'modifier_present', '아는'), ('길다', 'adjective', 'modifier_present', '긴'),
    ('그렇다', 'adjective', 'polite', '그래요'), ('하얗다', 'adjective', 'polite', '하얘요'), ('좋다', 'adjective', 'polite', '좋아요'),
    ('드시다', 'verb', 'honorific_past', '드셨어요'), ('있다', 'verb', 'background', '있는데'),
    ('크다', 'adjective', 'plain', '크다'), ('먹다', 'verb', 'plain', '먹는다'), ('갖다', 'verb', 'polite', '가져요'),
])
def test_forms(word, pos, form, want):
    assert kc.forms(word, pos)[form] == want


def test_words_spelled_alike():
    assert kc.forms('걷다', 'verb')['polite'] == '걸어요' and kc.forms('걷다', 'verb', 'regular')['polite'] == '걷어요'
    assert kc.forms('이르다', 'adjective')['polite'] == '일러요' and kc.forms('이르다', 'verb', '러')['polite'] == '이르러요'


def test_adjectives_have_no_action_forms():
    assert 'modifier_past' not in kc.forms('예쁘다', 'adjective')


def test_stored_conjugation_files_follow_the_rules():
    assert kc.problems() == []
