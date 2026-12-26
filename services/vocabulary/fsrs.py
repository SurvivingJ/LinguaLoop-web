"""
FSRS Scheduler — Free Spaced Repetition Scheduler

The published FSRS version 4 formula and its 17 weights, as in the authors' own
package (PyPI fsrs 1.0.0). tests/test_fsrs_parity.py compares with numbers from
that package. SQL public.fsrs_schedule_review is the same formula.
Two differences, both on purpose: a missed or hard learning step is due the next
day, not minutes later, so learning cards use the same memory formula as review
cards; and a miss never raises stability.

What each weight does (0-indexed, as in the JSON file):
  w0-w3   first stability for again, hard, good, easy
  w4-w7   difficulty: start, spread by first rating, step per rating, pull to w4
  w8-w10  growth of stability after a success
  w11-w14 stability after a miss
  w15 hard penalty, w16 easy bonus

Card states: new → learning → review ↔ relearning
Ratings: again (1), hard (2), good (3), easy (4)

References:
- https://github.com/open-spaced-repetition/fsrs4.5
"""

import json
import math
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from services.day_boundary import review_today


# FSRS-4.5 parameters. data/fsrs/fsrs45_params.json is the one source: this
# module reads it, and SQL public.fsrs_params() is generated from it by
# params_sql() (tests/test_fsrs_parity.py checks the migration still matches).
PARAMS_FILE = Path(__file__).resolve().parents[2] / 'data' / 'fsrs' / 'fsrs45_params.json'


def _load_params(path: Path = PARAMS_FILE) -> dict:
    raw = json.loads(path.read_text(encoding='utf-8'))
    w = [float(x) for x in raw['w']]
    if len(w) != 17:
        raise ValueError(f'FSRS-4.5 needs 17 weights, {path} has {len(w)}')
    return {
        'w': w,
        'request_retention': float(raw['request_retention']),
        'maximum_interval': int(raw['maximum_interval']),
    }


DEFAULT_PARAMS = _load_params()


def params_sql(params: dict | None = None) -> str:
    """The CREATE FUNCTION for SQL ``public.fsrs_params()`` built from the JSON file.

    Paste the output into a migration when the parameters change.
    """
    p = params or DEFAULT_PARAMS
    body = json.dumps({'w': p['w'], 'request_retention': p['request_retention'],
                       'maximum_interval': p['maximum_interval']}, separators=(', ', ': '))
    return (
        'CREATE OR REPLACE FUNCTION public.fsrs_params()\n'
        'RETURNS jsonb\n'
        'LANGUAGE sql\n'
        'IMMUTABLE PARALLEL SAFE\n'
        'SET search_path = public, pg_temp\n'
        "AS $fsrs$ SELECT '" + body + "'::jsonb $fsrs$;"
    )


# Rating constants
AGAIN = 1
HARD = 2
GOOD = 3
EASY = 4


@dataclass
class CardState:
    """Represents the current scheduling state of a flashcard."""
    stability: float = 0.0
    difficulty: float = 0.3
    due_date: date | None = None
    last_review: date | None = None
    reps: int = 0
    lapses: int = 0
    state: str = 'new'  # new, learning, review, relearning


def schedule_review(card: CardState, rating: int, review_date: date | None = None) -> CardState:
    """
    Schedule the next review based on the current card state and rating.

    Args:
        card: Current card state
        rating: 1=again, 2=hard, 3=good, 4=easy
        review_date: Date of this review (defaults to today on the app-wide
            FSRS review calendar, ``services.day_boundary.review_today``)

    Returns:
        Updated CardState with new scheduling parameters
    """
    if review_date is None:
        review_date = review_today()

    w = DEFAULT_PARAMS['w']
    request_retention = DEFAULT_PARAMS['request_retention']
    max_interval = DEFAULT_PARAMS['maximum_interval']

    if card.state == 'new':
        return _schedule_new(card, rating, review_date, w, request_retention, max_interval)
    elif card.state in ('learning', 'relearning'):
        return _schedule_learning(card, rating, review_date, w, request_retention, max_interval)
    else:  # review
        return _schedule_review(card, rating, review_date, w, request_retention, max_interval)


def next_gaps(card: CardState, review_date: date | None = None) -> list[int]:
    """Days until the card returns for each answer: [again, hard, good, easy]."""
    if review_date is None:
        review_date = review_today()
    return [(schedule_review(card, rating, review_date).due_date - review_date).days
            for rating in (AGAIN, HARD, GOOD, EASY)]


def _schedule_new(card, rating, review_date, w, retention, max_interval):
    """Schedule a new card's first review."""
    # Initial stability from rating
    s = w[rating - 1]
    # Initial difficulty
    d = _init_difficulty(w, rating)

    new_card = CardState(
        stability=s,
        difficulty=d,
        last_review=review_date,
        reps=1,
        lapses=1 if rating == AGAIN else 0,
    )

    if rating == AGAIN:
        new_card.state = 'learning'
        new_card.due_date = review_date + timedelta(days=1)
    elif rating == HARD:
        new_card.state = 'learning'
        new_card.due_date = review_date + timedelta(days=1)
    elif rating == GOOD:
        new_card.state = 'review'
        interval = _next_interval(s, retention, max_interval)
        new_card.due_date = review_date + timedelta(days=interval)
    else:  # easy
        new_card.state = 'review'
        interval = _next_interval(s, retention, max_interval)
        new_card.due_date = review_date + timedelta(days=max(interval, 4))

    return new_card


def _schedule_learning(card, rating, review_date, w, retention, max_interval):
    """Schedule a card in learning/relearning state."""
    d = _next_difficulty(w, card.difficulty, rating)
    elapsed_days = _elapsed_days(card, review_date)
    if rating == AGAIN:
        s = _stability_after_failure(w, card.stability, d, elapsed_days)
    else:
        s = _stability_after_success(w, card.stability, d, elapsed_days, rating)

    new_card = CardState(
        stability=s,
        difficulty=d,
        last_review=review_date,
        reps=card.reps + 1,
        lapses=card.lapses + (1 if rating == AGAIN else 0),
    )

    if rating == AGAIN:
        new_card.state = 'relearning' if card.state == 'review' else 'learning'
        new_card.due_date = review_date + timedelta(days=1)
    elif rating == HARD:
        new_card.state = card.state
        new_card.due_date = review_date + timedelta(days=1)
    elif rating == GOOD:
        new_card.state = 'review'
        interval = _next_interval(s, retention, max_interval)
        new_card.due_date = review_date + timedelta(days=max(interval, 1))
    else:  # easy
        new_card.state = 'review'
        interval = _next_interval(s, retention, max_interval)
        new_card.due_date = review_date + timedelta(days=max(interval, 4))

    return new_card


def _schedule_review(card, rating, review_date, w, retention, max_interval):
    """Schedule a card in review state."""
    elapsed_days = _elapsed_days(card, review_date)
    d = _next_difficulty(w, card.difficulty, rating)

    new_card = CardState(
        difficulty=d,
        last_review=review_date,
        reps=card.reps + 1,
    )

    if rating == AGAIN:
        s = _stability_after_failure(w, card.stability, d, elapsed_days)
        new_card.stability = s
        new_card.state = 'relearning'
        new_card.lapses = card.lapses + 1
        new_card.due_date = review_date + timedelta(days=1)
    else:
        s = _stability_after_success(w, card.stability, d, elapsed_days, rating)
        new_card.stability = s
        new_card.state = 'review'
        new_card.lapses = card.lapses
        interval = _next_interval(s, retention, max_interval)

        if rating == HARD:
            interval = max(interval, 1)
        elif rating == EASY:
            interval = max(interval, elapsed_days + 1)

        new_card.due_date = review_date + timedelta(days=interval)

    return new_card


# ============================================================================
# FSRS MATH
# ============================================================================

def _init_difficulty(w, rating):
    """Initial difficulty from first rating."""
    d = w[4] - (rating - 3) * w[5]
    return min(10.0, max(1.0, d))


def _next_difficulty(w, d, rating):
    """Step difficulty by the rating, then pull it slightly towards the start value."""
    stepped = d - w[6] * (rating - 3)
    return min(10.0, max(1.0, w[7] * w[4] + (1 - w[7]) * stepped))


def _elapsed_days(card, review_date):
    return max((review_date - card.last_review).days, 0) if card.last_review else 0


def retrievability(elapsed_days, stability):
    """Chance of recall after ``elapsed_days``: 0.9 when they equal the stability.

    The one forgetting curve. ``_next_interval`` is this formula solved for days,
    and SQL ``bkt_apply_decay`` uses it too.
    """
    return 1 / (1 + elapsed_days / (9 * stability))


def _next_interval(stability, retention, max_interval):
    """Calculate next interval from stability and target retention."""
    interval = stability * 9 * (1 / retention - 1)
    return min(max(round(interval), 1), max_interval)


MIN_STABILITY = 0.1


def _stability_after_success(w, s, d, elapsed_days, rating):
    """Stability after a right answer. Same-day repeats add nothing (recall is 1)."""
    s = max(s, MIN_STABILITY)
    r = retrievability(elapsed_days, s)
    growth = (
        math.exp(w[8]) * (11 - d) * math.pow(s, -w[9])
        * (math.exp((1 - r) * w[10]) - 1)
        * (w[15] if rating == HARD else 1)
        * (w[16] if rating == EASY else 1)
    )
    return s * (1 + growth)


def _stability_after_failure(w, s, d, elapsed_days):
    """Stability after a miss: never higher than it was."""
    s = max(s, MIN_STABILITY)
    r = retrievability(elapsed_days, s)
    s_new = (
        w[11] * math.pow(d, -w[12]) * (math.pow(s + 1, w[13]) - 1)
        * math.exp((1 - r) * w[14])
    )
    return max(min(s_new, s), MIN_STABILITY)


def difficulty_from_p_known(p_known: float) -> float:
    """
    Map BKT p_known to initial FSRS difficulty.

    Low p_known → hard card (high difficulty)
    High p_known → easy card (low difficulty)
    """
    if p_known < 0.3:
        return 7.0  # Hard
    elif p_known < 0.5:
        return 5.5  # Medium-hard
    elif p_known < 0.7:
        return 4.0  # Medium
    else:
        return 2.5  # Easy
