"""Flashcards that are not shown: never reviewed, for a word the app rates as known (ADR-094).

Cards are made for every word met in a test, so an advanced learner's deck fills with common words they
were never asked about. Such a card is not due, and it comes back by itself if the word is missed. A card
that was reviewed once keeps its schedule.
"""

from __future__ import annotations

from services.pagination import fetch_all
from services.prestudy import rated_known


def known_new_cards(db, user_id: str, language_id: int) -> set[int]:
    """Ids of the learner's never-reviewed cards whose word is rated known (quarantined senses left out,
    as in every due query)."""
    cards = fetch_all(lambda: db.table('user_flashcards')
                      .select('id, sense_id, dim_word_senses!inner(calibration_anchor_blocklist())')
                      .is_('dim_word_senses.calibration_anchor_blocklist', 'null')
                      .eq('user_id', user_id).eq('language_id', language_id).eq('state', 'new').order('id'))
    known = rated_known(db, user_id, language_id, [c['sense_id'] for c in cards])
    return {int(c['id']) for c in cards if int(c['sense_id']) in known}
