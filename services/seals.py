"""The seal calendar on Today (ADR-081).

Each day the learner studied gets a seal. A *full* seal means the whole daily session was
finished that day; a *part* seal means at least one activity (a test, a session block, a
practice round). The seal carries a character the learner learnt that day: the word first met
that day that they now know best, or, on a day with no new word, a word they practised that
day. For Chinese and Japanese that is the word's first Han character; for other languages its
first letter.

"Finished the whole session" is recorded once, when the server sees every required item of the
day's queue done (``mark_session_done``): the block id ``session_done`` is added to that day's
``daily_test_loads.completed_blocks``. Nothing else reads it as a block.

Two writes: that block id, and the last month whose scroll opened (``take_month_end``). No new table.
"""

from __future__ import annotations

import calendar
import logging
import re
import unicodedata
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Dict, List, Optional

from services.concurrency import run_parallel
from services.day_boundary import local_date, resolve_zone
from services.vocabulary.usual_spelling import shown

logger = logging.getLogger(__name__)

SESSION_DONE_BLOCK_ID = 'session_done'
CJK_LANGUAGE_IDS = {1, 3}  # zh, ja (services/language_registry.py)
MONTH_END_SEEN = 'month_end_seen'  # users.exercise_preferences: the last month whose scroll opened
MONTH_END_DAYS = 7  # the scroll of a month opens by itself in the first week of the next one
STATUS_RANK = {'known': 3, 'probably_known': 2, 'learning': 1}
MONTH_RE = re.compile(r'^(\d{4})-(0[1-9]|1[0-2])$')
_WORD_ROW_LIMIT = 3000


# ---------------------------------------------------------------------------
# Month-end scroll
# ---------------------------------------------------------------------------

def take_month_end(db, user_id: str, today: date) -> Optional[str]:
    """Last month as 'YYYY-MM' when its scroll should open by itself, else None. Once per learner and
    month, on whichever device and language asks first, and only in the first week of the new month.
    The month is recorded before it is returned; never raises."""
    if today.day > MONTH_END_DAYS:
        return None
    month = (today.replace(day=1) - timedelta(days=1)).strftime('%Y-%m')
    try:
        row = db.table('users').select('exercise_preferences').eq('id', user_id).limit(1).execute().data
        prefs = (row[0].get('exercise_preferences') if row else None) or {}
        if not row or prefs.get(MONTH_END_SEEN) == month:
            return None
        db.table('users').update({'exercise_preferences': {**prefs, MONTH_END_SEEN: month}}) \
            .eq('id', user_id).execute()
    except Exception as exc:
        logger.warning('month-end scroll not recorded user=%s: %s', user_id, exc)
        return None
    return month


# ---------------------------------------------------------------------------
# Session done
# ---------------------------------------------------------------------------

def is_session_done(payload: Dict[str, Any]) -> bool:
    """True when a GET /api/study-session payload has a queue and every
    required (non-bonus) item in it is complete."""
    queue = (payload or {}).get('queue') or []
    required = [q for q in queue if not q.get('is_bonus')]
    return bool(required) and all(q.get('is_completed') for q in required)


def mark_session_done(db, user_id: str, language_id: int, load_date: str,
                      payload: Dict[str, Any]) -> bool:
    """Record that the day's session was finished, once. Returns True when the day
    is (now or already) marked. Never raises: a failed write only means a part seal."""
    if not is_session_done(payload):
        return False
    try:
        res = (db.table('daily_test_loads').select('id, completed_blocks')
               .eq('user_id', user_id).eq('language_id', language_id)
               .eq('load_date', load_date).limit(1).execute())
        if not res.data:
            return False
        row = res.data[0]
        blocks = list(row.get('completed_blocks') or [])
        if SESSION_DONE_BLOCK_ID in blocks:
            return True
        blocks.append(SESSION_DONE_BLOCK_ID)
        db.table('daily_test_loads').update({'completed_blocks': blocks}).eq('id', row['id']).execute()
        return True
    except Exception as exc:  # noqa: BLE001 - a seal must never break the session
        logger.warning('mark_session_done failed user=%s lang=%s: %s', user_id, language_id, exc)
        return False


# ---------------------------------------------------------------------------
# Glyphs
# ---------------------------------------------------------------------------

def _is_han(ch: str) -> bool:
    try:
        name = unicodedata.name(ch)
    except ValueError:
        return False
    return name.startswith('CJK UNIFIED IDEOGRAPH') or name.startswith('CJK COMPATIBILITY IDEOGRAPH')


def glyph_for(lemma: Optional[str], language_id: int) -> Optional[str]:
    """The seal's character: the first Han character of a Chinese or Japanese word
    (its first character when it has none, e.g. a kana word), else the word's first
    letter in upper case."""
    text = (lemma or '').strip()
    if not text:
        return None
    if language_id in CJK_LANGUAGE_IDS:
        for ch in text:
            if _is_han(ch):
                return ch
        return text[0]
    for ch in text:
        if ch.isalpha():
            return ch.upper()
    return text[0]


# ---------------------------------------------------------------------------
# Month
# ---------------------------------------------------------------------------

def parse_month(value: Optional[str], today: date) -> Optional[date]:
    """First day of the month 'YYYY-MM' (default: today's month), or None when malformed."""
    if not value:
        return today.replace(day=1)
    m = MONTH_RE.match(str(value).strip())
    if not m:
        return None
    return date(int(m.group(1)), int(m.group(2)), 1)


def _utc_bounds(first: date, last: date, zone) -> tuple[str, str]:
    start = datetime.combine(first, time.min, tzinfo=zone).astimezone(timezone.utc)
    end = datetime.combine(last + timedelta(days=1), time.min, tzinfo=zone).astimezone(timezone.utc)
    return start.isoformat(), end.isoformat()


def _local_day(ts: Optional[str], zone) -> Optional[str]:
    if not ts:
        return None
    try:
        moment = datetime.fromisoformat(str(ts).replace('Z', '+00:00'))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(zone).date().isoformat()


def _active(load: Dict[str, Any]) -> bool:
    blocks = [b for b in (load.get('completed_blocks') or []) if b != SESSION_DONE_BLOCK_ID]
    return bool(blocks or (load.get('completed_test_ids') or []))


def _pick_words(rows: List[Dict[str, Any]], zone, days: set) -> Dict[str, Dict[str, Any]]:
    """day -> the knowledge row to show: first met that day and now best known, else the
    best-known word practised that day."""
    def rank(r):
        return (STATUS_RANK.get(r.get('status') or '', 0), float(r.get('p_known') or 0),
                -(r.get('sense_id') or 0))

    learnt: Dict[str, Dict[str, Any]] = {}
    met: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        d_new = _local_day(r.get('created_at'), zone)
        if d_new in days and (d_new not in learnt or rank(r) > rank(learnt[d_new])):
            learnt[d_new] = r
        d_seen = _local_day(r.get('last_evidence_at'), zone)
        if d_seen in days and (d_seen not in met or rank(r) > rank(met[d_seen])):
            met[d_seen] = r
    out = {d: dict(r, _how='learnt') for d, r in learnt.items()}
    for d, r in met.items():
        out.setdefault(d, dict(r, _how='met'))
    return out


def _lemmas(db, sense_ids: List[int], language_id: int) -> Dict[int, str]:
    out: Dict[int, str] = {}
    for i in range(0, len(sense_ids), 200):
        part = sense_ids[i:i + 200]
        rows = (db.table('dim_word_senses').select('id, dim_vocabulary!inner(lemma)')
                .in_('id', part).execute().data or [])
        for r in rows:
            voc = r.get('dim_vocabulary') or {}
            if isinstance(voc, list):
                voc = voc[0] if voc else {}
            if voc.get('lemma'):
                out[int(r['id'])] = shown(voc['lemma'], language_id)
    return out


def month_seals(db, user_id: str, language_id: int, month_start: date, tz_name: Any,
                now: Optional[datetime] = None) -> Dict[str, Any]:
    """The seals of one month for (user, language).

    Returns {'month': 'YYYY-MM', 'today': ISO date, 'days_in_month', 'first_weekday' (0 =
    Monday), 'complete' (the month is over), 'days': [{'date', 'kind': 'full' | 'part',
    'glyph', 'word', 'how': 'learnt' | 'met' | None}]}, days in date order.
    """
    zone = resolve_zone(tz_name)
    today = local_date(tz_name, now)
    n_days = calendar.monthrange(month_start.year, month_start.month)[1]
    last = month_start.replace(day=n_days)
    first_iso, last_iso = month_start.isoformat(), last.isoformat()

    start_utc, end_utc = _utc_bounds(month_start, last, zone)
    loads, rounds, words = (rows or [] for rows in run_parallel(
        lambda: db.table('daily_test_loads')
        .select('load_date, completed_blocks, completed_test_ids')
        .eq('user_id', user_id).eq('language_id', language_id)
        .gte('load_date', first_iso).lte('load_date', last_iso).execute().data,
        lambda: db.table('user_exercise_sessions').select('load_date, completed_ids')
        .eq('user_id', user_id).eq('language_id', language_id)
        .gte('load_date', first_iso).lte('load_date', last_iso).execute().data,
        lambda: db.table('user_vocabulary_knowledge')
        .select('sense_id, p_known, status, created_at, last_evidence_at')
        .eq('user_id', user_id).eq('language_id', language_id)
        .or_(f'and(created_at.gte.{start_utc},created_at.lt.{end_utc}),'
             f'and(last_evidence_at.gte.{start_utc},last_evidence_at.lt.{end_utc})')
        .limit(_WORD_ROW_LIMIT).execute().data,
    ))

    kind: Dict[str, str] = {}
    for load in loads:
        d = str(load.get('load_date'))[:10]
        if SESSION_DONE_BLOCK_ID in (load.get('completed_blocks') or []):
            kind[d] = 'full'
        elif _active(load):
            kind.setdefault(d, 'part')
    for r in rounds:
        if r.get('completed_ids'):
            kind.setdefault(str(r.get('load_date'))[:10], 'part')

    month_days = {(month_start + timedelta(days=i)).isoformat() for i in range(n_days)}
    # A word first met on a day with no other record still means the learner studied.
    for r in words:
        d = _local_day(r.get('created_at'), zone)
        if d in month_days:
            kind.setdefault(d, 'part')
    picked = _pick_words(words, zone, set(kind))
    lemma = _lemmas(db, sorted({int(r['sense_id']) for r in picked.values() if r.get('sense_id')}), language_id)

    days = []
    for d in sorted(kind):
        if d not in month_days or d > today.isoformat():
            continue
        row = picked.get(d)
        word = lemma.get(int(row['sense_id'])) if row and row.get('sense_id') else None
        days.append({
            'date': d,
            'kind': kind[d],
            'word': word,
            'glyph': glyph_for(word, language_id),
            'how': row.get('_how') if row and word else None,
        })
    return {
        'month': month_start.strftime('%Y-%m'),
        'today': today.isoformat(),
        'days_in_month': n_days,
        'first_weekday': month_start.weekday(),
        'complete': last < today,
        'days': days,
    }
