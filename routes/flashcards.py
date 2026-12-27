# routes/flashcards.py
"""Flashcard routes — due cards and SRS review."""

from flask import Blueprint, g, request
from datetime import date, datetime
import logging

from middleware.auth import jwt_required as supabase_jwt_required
from routes.common import get_db
from services.concurrency import run_parallel
from services.day_boundary import review_today
from services.study_time import clamp_active_ms, credit_study_time, parse_client_event_id
from services.vocabulary.example_sentences import contains_word
from services.vocabulary.fsrs import CardState, next_gaps, schedule_review
from services.pinyin_format import display_pronunciation
from services.vocabulary.knowledge_service import VocabularyKnowledgeService
from services.vocabulary.known_cards import known_new_cards
from services.vocabulary.usual_spelling import shown
from utils.responses import api_errors, ApiResponse, api_success, bad_request, not_found
from utils.validation import json_body, require_language_id

logger = logging.getLogger(__name__)
flashcards_bp = Blueprint("flashcards", __name__)

# FSRS rating constants
GOOD = 3

# Due-deck cap. The session player slices 10-15 cards per block across
# several blocks and the standalone page renders the whole deck, so the
# default must cover a large real deck in one response; 500 does, while
# staying well under PostgREST's ~1000-row ceiling, past which it used to
# truncate silently (arbitrary subset, no signal to the client). Callers
# may ask for up to 1000; the response says when the deck was cut.
DEFAULT_DUE_LIMIT = 500
MAX_DUE_LIMIT = 1000


def _parse_due_limit() -> int:
    """`limit` query param, clamped like routes/tests/catalog.py's:
    missing/invalid/0 -> default, otherwise clamped to [1, MAX]."""
    raw = request.args.get('limit', DEFAULT_DUE_LIMIT, type=int) or DEFAULT_DUE_LIMIT
    return min(max(raw, 1), MAX_DUE_LIMIT)


def _card_state(row: dict) -> CardState:
    """The scheduler's view of a ``user_flashcards`` row."""
    last_review = row.get('last_review')
    return CardState(
        stability=row.get('stability') or 0.0,
        difficulty=row.get('difficulty') or 0.3,
        due_date=date.fromisoformat(row['due_date']) if row.get('due_date') else None,
        last_review=(
            datetime.fromisoformat(last_review.replace('Z', '+00:00')).date()
            if last_review else None),
        reps=row.get('reps') or 0,
        lapses=row.get('lapses') or 0,
        state=row.get('state') or 'new',
    )


@flashcards_bp.route('/due', methods=['GET'])
@supabase_jwt_required
@api_errors("Failed to fetch flashcards")
@require_language_id
def get_due_cards(language_id: int) -> ApiResponse:
    """Fetch due flashcards for today, soonest due first.

    Query params:
        language_id: required
        limit: optional, default 500, clamped to [1, 1000] (see
            DEFAULT_DUE_LIMIT). One extra row is fetched to report
            `truncated` when more cards are due than were returned.
    """
    current_user_id = g.current_user_id
    limit = _parse_due_limit()

    db = get_db()
    # FSRS review calendar (one app-wide time zone, TASK-1211): the same
    # date the review writer stamps.
    review_day = review_today()
    today = review_day.isoformat()

    # Only columns the response (or the gloss swap below) reads. Stability,
    # difficulty and last_review feed next_days; lapses, the sense id
    # (already on the card as sense_id) and frequency_rank are not needed.
    # A sense on the quarantine list (a wrong entry, or not a word) is no card.
    # `id` is the stable tiebreak for cards sharing a due_date, so the cap
    # cuts the same tail every time. New cards of words rated known are read
    # and dropped, so they do not use up the cap.
    known = known_new_cards(db, current_user_id, language_id)
    response = db.table('user_flashcards') \
        .select(
            'id, sense_id, due_date, reps, state, stability, difficulty, '
            'last_review, example_sentence, '
            'audio_url, '
            'dim_word_senses!inner(vocab_id, definition, pronunciation, '
            '  example_sentence, sense_rank, definition_level, '
            '  dim_vocabulary(lemma, language_id), calibration_anchor_blocklist())'
        ) \
        .is_('dim_word_senses.calibration_anchor_blocklist', 'null') \
        .eq('user_id', current_user_id) \
        .eq('language_id', language_id) \
        .or_(f'due_date.lte.{today},state.eq.new') \
        .order('due_date') \
        .order('id') \
        .limit(limit + 1 + len(known)) \
        .execute()

    rows = [r for r in response.data or [] if r['id'] not in known]
    truncated = len(rows) > limit
    rows = rows[:limit]

    # Swap in the learner's preferred-language gloss (users.native_language_id),
    # batched across every due card in one query rather than per-card.
    # Skipped entirely when nothing is due: the preference read (users
    # query on a cold cache) bought nothing for an empty deck.
    gloss_rows = []
    if rows:
        from services.vocabulary.gloss_lookup import (
            apply_definition_language_preference,
            get_user_definition_language_id,
        )
        for row in rows:
            sense = row.get('dim_word_senses') or {}
            vocab = sense.get('dim_vocabulary') or {}
            gloss_rows.append({
                'vocab_id': sense.get('vocab_id'),
                'sense_rank': sense.get('sense_rank'),
                'definition_level': sense.get('definition_level'),
                'definition': sense.get('definition', ''),
                'language_id': vocab.get('language_id'),
            })
        preferred_lang_id = get_user_definition_language_id(db, current_user_id)
        apply_definition_language_preference(db, gloss_rows, preferred_lang_id)

    cards = []
    for row, gloss_row in zip(rows, gloss_rows):
        sense = row.get('dim_word_senses') or {}
        vocab = sense.get('dim_vocabulary') or {}
        lemma = vocab.get('lemma', '')
        # The card's own example, else the sense's, else none: never one
        # without the word.
        example = next((s for s in (row.get('example_sentence'), sense.get('example_sentence'))
                        if contains_word(s, lemma, language_id, sense.get('pronunciation'))), '')
        cards.append({
            'card_id': row['id'],
            'sense_id': row['sense_id'],
            'lemma': shown(lemma, language_id),
            'definition': gloss_row['definition'],
            'definition_language_id': gloss_row['definition_language_id'],
            'definition_is_gloss': gloss_row['definition_is_gloss'],
            # Set when this meaning has no gloss: the player says so, and shows
            # the word's main meaning in the learner's language if it has one.
            'definition_untranslated': gloss_row['definition_untranslated'],
            'main_gloss': gloss_row['main_gloss'],
            # Chinese in tone-marked pinyin only (TASK-999); display field,
            # nothing grades against it. Other languages as stored.
            'pronunciation': display_pronunciation(
                sense.get('pronunciation'), language_id=vocab.get('language_id') or language_id),
            'example_sentence': example,
            'audio_url': row.get('audio_url'),
            'state': row['state'],
            'reps': row['reps'],
            'due_date': row.get('due_date'),
            # Days until the card returns after Again / Hard / Good / Easy.
            'next_days': next_gaps(_card_state(row), review_day),
        })

    return api_success({
        'cards': cards, 'total': len(cards),
        'truncated': truncated, 'limit': limit,
    })


@flashcards_bp.route('/review', methods=['POST'])
@supabase_jwt_required
@api_errors("Failed to submit review")
def submit_review() -> ApiResponse:
    """Submit a flashcard review rating.

    Accepts:
        {"card_id": 123, "rating": 3}  // 1=again, 2=hard, 3=good, 4=easy
    Optional (weekly-minutes): ``active_ms`` (client active time on the card)
    and ``client_event_id`` (uuid). Both are required for the review to be
    credited to the study-time ledger; ``active_ms`` is clamped server-side.
    """
    current_user_id = g.current_user_id

    data = json_body()
    card_id = data.get('card_id')
    rating = data.get('rating')

    if not card_id or rating not in (1, 2, 3, 4):
        return bad_request("card_id and valid rating (1-4) required")

    db = get_db()

    card_resp = db.table('user_flashcards') \
        .select('id, sense_id, language_id, stability, difficulty, due_date, '
                'last_review, reps, lapses, state') \
        .eq('id', card_id) \
        .eq('user_id', current_user_id) \
        .single() \
        .execute()

    if not card_resp.data:
        return not_found("Card not found")

    row = card_resp.data

    card = _card_state(row)

    today = review_today()
    new_card = schedule_review(card, rating, today)

    update_data = {
        'stability': new_card.stability,
        'difficulty': new_card.difficulty,
        'due_date': new_card.due_date.isoformat() if new_card.due_date else None,
        'last_review': today.isoformat(),
        'reps': new_card.reps,
        'lapses': new_card.lapses,
        'state': new_card.state,
        'updated_at': 'now()',
    }

    # The card write, the BKT update and the study-time credit are independent:
    # run them side by side (one round trip of waiting instead of three or four;
    # efficiency review 2026-12-19). A failed card write still fails the review.
    knowledge_svc = VocabularyKnowledgeService(db)
    is_correct = rating >= GOOD
    event_id = parse_client_event_id(data.get('client_event_id'))
    active_ms = clamp_active_ms('flashcard', data.get('active_ms')) if event_id else None

    def _write_card():
        db.table('user_flashcards') \
            .update(update_data) \
            .eq('id', card_id) \
            .execute()

    def _update_bkt():
        # good/easy count as correct, again as wrong
        knowledge_svc.update_from_word_test(
            user_id=current_user_id,
            sense_id=row['sense_id'],
            is_correct=is_correct,
            language_id=row['language_id'],
            exercise_type='text_flashcard',
        )

    def _credit_time():
        # Weekly minutes: best-effort credit, never fails the review.
        if event_id:
            credit_study_time(
                db, current_user_id, row['language_id'], 'flashcard',
                active_ms, 'flashcard_review', event_id,
            )

    run_parallel(_write_card, _update_bkt, _credit_time)

    return api_success({
        'next_due': new_card.due_date.isoformat() if new_card.due_date else None,
        # What each button would do if the card is shown again today.
        'next_days': next_gaps(new_card, today),
        'new_state': new_card.state,
        'stability': round(new_card.stability, 2),
    })
