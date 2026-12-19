"""Post-test word quiz: wrong options for glossed words come from the gloss pool
(code review 2026-12-11; get_quiz_distractors averaged 1.7 s per word)."""

import pytest

from services.vocabulary.knowledge_service import VocabularyKnowledgeService
from services.vocabulary_ladder import definition_serving as ds
from tests.test_definition_serving import EN, JA, FakeDB, _tables


@pytest.fixture(autouse=True)
def _fresh_pools():
    ds.reset_cache()
    yield
    ds.reset_cache()

KEY = 'a human; a person — the human species or one of its members'


def test_pool_fills_wrong_options_without_a_database_call():
    db = FakeDB(_tables())
    svc = VocabularyKnowledgeService(db)
    out = svc._pool_distractors(JA, EN, {100: KEY},
                                {100: {'vocab_id': 1, 'definition_level': 'standard'}})
    picks = [d['definition'] for d in out[100]]
    assert len(picks) == ds.DISTRACTORS and len(set(picks)) == ds.DISTRACTORS
    assert KEY not in picks and 'a person' not in picks          # never the word's own gloss
    assert not any(p.startswith('to ') for p in picks)          # same part of speech
    assert all(d['lemma'] is None for d in out[100])


def test_word_the_pool_cannot_fill_is_left_for_the_rpc():
    db = FakeDB(_tables(extra_nouns=0, extra_verbs=0))
    svc = VocabularyKnowledgeService(db)
    out = svc._pool_distractors(JA, EN, {100: KEY},
                                {100: {'vocab_id': 1, 'definition_level': 'standard'}})
    assert out == {}


def test_missing_meaning_is_skipped():
    db = FakeDB(_tables())
    assert VocabularyKnowledgeService(db)._pool_distractors(JA, EN, {100: KEY}, {}) == {}
