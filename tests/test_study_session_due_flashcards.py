"""Flashcards blocks follow the cards due now, not the count fixed at solve time.

A learner reviewed the whole deck (first block in the session, the rest
elsewhere) and Today still asked for a second block of 10 cards.
"""

from unittest.mock import MagicMock, patch

import pytest

from services.study_session import session
from services.study_session.queue import build_surface_items, size_flashcard_blocks

TARGETS = {'surface_counts': {'flashcards': 2}}


def _sized(due, completed=()):
    queue = build_surface_items(TARGETS, list(completed))
    return [(i['id'], i['cards'], i['is_completed'])
            for i in size_flashcard_blocks(queue, due)]


@pytest.mark.parametrize('due, completed, expected', [
    (0, ['flashcards_1'], [('flashcards_1', 10, True), ('flashcards_2', 0, True)]),
    (6, ['flashcards_1'], [('flashcards_1', 10, True), ('flashcards_2', 6, False)]),
    (16, [], [('flashcards_1', 10, False), ('flashcards_2', 6, False)]),
    (31, [], [('flashcards_1', 10, False), ('flashcards_2', 10, False)]),
    (8, [], [('flashcards_1', 8, False), ('flashcards_2', 0, True)]),
])
def test_blocks_take_the_due_cards_in_order(due, completed, expected):
    assert _sized(due, completed) == expected


def _apply(outcome):
    queue = build_surface_items(TARGETS, ['flashcards_1'])
    with patch.object(session, 'complete_block') as done:
        out = session._with_due_flashcards(MagicMock(), 'u', 3, '2026-12-22', queue, outcome)
    return queue, out, done


def test_emptied_block_is_recorded_as_done():
    _, out, done = _apply((0, None))
    assert out[1]['is_completed']
    done.assert_called_once()
    assert done.call_args.args[1:] == ('u', 3, '2026-12-22', 'flashcards_2')


def test_failed_count_leaves_the_plan_alone():
    queue, out, done = _apply((None, RuntimeError('down')))
    assert out == queue
    done.assert_not_called()


def test_due_count_uses_the_review_day_filter():
    db = MagicMock()
    query = db.table.return_value.select.return_value.is_.return_value.eq.return_value.eq.return_value
    query.or_.return_value.limit.return_value.execute.return_value.count = 0
    with patch.object(session, 'review_today_iso', return_value='2026-12-22'):
        assert session.due_card_count(db, 'u', 3) == 0
    query.or_.assert_called_once_with('due_date.lte.2026-12-22,state.eq.new')


def test_session_payload_ticks_off_a_deck_reviewed_elsewhere():
    """The reported case, through build_study_session."""
    row = {'daily_session_targets': TARGETS, 'completed_blocks': ['flashcards_1']}
    tests = MagicMock()
    tests.get_or_create_daily_load.return_value = {'tests': [], 'load_date': '2026-12-22'}
    practice = MagicMock()
    practice.admit_daily_new_words.return_value = {}
    practice.new_word_state.return_value = None
    with patch.object(session, '_today_load_row', return_value=row), \
            patch.object(session, 'due_card_count', return_value=0), \
            patch.object(session, 'complete_block') as done:
        payload = session.build_study_session(
            MagicMock(), 'u', 3, '2026-12-22', test_service=tests,
            practice_service=practice, mpnw=lambda: 3.0)
    cards = [i for i in payload['queue'] if i['kind'] == 'flashcards']
    assert [i['is_completed'] for i in cards] == [True, True]
    assert done.call_args.args[-1] == 'flashcards_2'
