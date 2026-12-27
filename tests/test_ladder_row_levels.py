"""Every new user_word_ladder row gets the levels of its word's language.

zh and ja have no L5/L8 exercises. A row that lists level 5 can never clear
ring 2 (``ladder_ring_families`` then asks for a collocation answer), so no
writer may fall back to English or to the column's all-nine default.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from services.intro_drill import word_levels
from services.vocabulary_ladder.ladder_service import LadderService, active_levels_for_senses

SEVEN = [1, 2, 3, 4, 6, 7, 9]
NINE = list(range(1, 10))
CLASSES = {1: 'action', 2: 'function', 3: 'proper', 4: None}


def _db(classes=CLASSES, fail=False, exercises=()):
    """Fake client: dim_word_senses returns ``classes``, exercises ``(sense, level)``
    pairs; ladder upserts are kept."""
    written = []

    def table(name):
        q = MagicMock()
        for method in ('select', 'eq', 'in_'):
            getattr(q, method).return_value = q
        if name == 'dim_word_senses':
            q.execute.return_value = SimpleNamespace(data=[
                {'id': sid, 'dim_vocabulary': {'semantic_class': sc}} for sid, sc in classes.items()])
            if fail:
                q.execute.side_effect = RuntimeError('db down')
        elif name == 'exercises':
            q.execute.return_value = SimpleNamespace(data=[
                {'word_sense_id': s, 'ladder_level': lv} for s, lv in exercises])
        else:
            q.execute.return_value = SimpleNamespace(data=[])
            q.upsert.side_effect = lambda rows, **kw: (written.extend(rows), q)[1]
        return q

    return SimpleNamespace(table=table), written


@pytest.mark.parametrize('language_id, action', [(1, SEVEN), (2, NINE), (3, SEVEN)])
def test_levels_follow_the_language(language_id, action):
    db, _ = _db()
    assert active_levels_for_senses(db, [1, 2, 3, 4], language_id) == {
        1: action, 2: [1, 2, 3, 6, 7], 3: [], 4: action}


def test_an_unreadable_word_still_gets_the_language_levels():
    db, _ = _db(fail=True)
    assert active_levels_for_senses(db, [1], 3) == {1: SEVEN}


def test_a_proper_noun_does_not_stop_the_other_words_being_seeded(monkeypatch):
    db, written = _db()
    monkeypatch.setattr(LadderService, '_intro_fields', lambda self, u, lang: {})

    rows = LadderService(db).init_ladders('u1', [1, 3], 3, {})

    assert [r['sense_id'] for r in rows] == [1]
    assert written[0]['active_levels'] == SEVEN


def test_a_drilled_proper_noun_keeps_a_usable_ladder():
    db, _ = _db()
    assert word_levels(db, [1, 3], 1) == {1: SEVEN, 3: SEVEN}


def test_a_skill_without_exercises_is_not_asked_for():
    """TASK-1372: 1 has no meaning_recall exercise (level 3); 2 has no exercise at all."""
    db, _ = _db(exercises=[(1, 1), (1, 4), (1, 7)])
    assert active_levels_for_senses(db, [1, 2], 1) == {1: [1, 2, 4, 6, 7, 9], 2: [1, 2, 3, 6, 7]}
