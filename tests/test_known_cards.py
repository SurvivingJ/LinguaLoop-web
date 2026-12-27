"""New flashcards of words rated known are not shown (ADR-094)."""

from services.vocabulary import known_cards
from tests.study_plan_route_harness import FakeDB


def test_only_new_cards_of_known_words(monkeypatch):
    asked = []
    cards = [{'id': 1, 'sense_id': 11, 'user_id': 'u', 'language_id': 1, 'state': 'new'},
             {'id': 2, 'sense_id': 12, 'user_id': 'u', 'language_id': 1, 'state': 'new'}]
    monkeypatch.setattr(known_cards, 'fetch_all', lambda _query: cards)
    monkeypatch.setattr(known_cards, 'rated_known',
                        lambda _db, user, lang, ids: asked.append((user, lang, ids)) or {11})
    assert known_cards.known_new_cards(FakeDB({}), 'u', 1) == {1}
    assert asked == [('u', 1, [11, 12])]


def test_the_count_agrees_with_the_list(monkeypatch):
    from services.study_session import session
    monkeypatch.setattr(session, '_due_rows', lambda *_a: 7)
    monkeypatch.setattr(known_cards, 'known_new_cards', lambda *_a: {1, 2, 3})
    assert session.due_card_count(None, 'u', 1) == 4
