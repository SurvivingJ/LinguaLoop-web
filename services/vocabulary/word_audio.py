"""Recordings of single words.

A word's only recording is the one its listening exercise plays
(``phonetic_recognition``, field ``audio_url``, written by
scripts/backfill_exercise_audio.py). Flashcards keep a copy of the address
(``user_flashcards.audio_url``), so showing a deck reads no exercise content:
the copy is made when a card is created, and scripts/fill_flashcard_audio.py
adds it to cards older than their recording.
"""

from __future__ import annotations

from typing import Iterable, Optional

from services.concurrency import read_chunks
from services.exercise_content import store

EXERCISE_TYPE = 'phonetic_recognition'


def urls_for_senses(db, language_id: int, sense_ids: Iterable[int], *,
                    deadline_s: Optional[float] = None) -> dict[int, str]:
    """sense_id -> address of the word's recording, for the senses that have one."""
    ids = sorted({int(s) for s in sense_ids})
    rows = read_chunks(lambda chunk: (
        db.table('exercises')
        .select(store.select_columns('id, word_sense_id, {content}'))
        .eq('language_id', language_id).eq('exercise_type', EXERCISE_TYPE).eq('is_active', True)
        .in_('word_sense_id', chunk).execute().data or []), ids)
    if not rows:
        return {}
    store.hydrate(rows, language_id=language_id, max_senses=len(ids), deadline_s=deadline_s)
    return {int(r['word_sense_id']): r['content']['audio_url']
            for r in rows if (r.get('content') or {}).get('audio_url')}
