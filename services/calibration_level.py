"""Level test: every word of one exam level (HSK, JLPT), its meaning then its reading (ADR-095, TASK-1399).

A level test is a vocabulary-check session with ``mode = 'level'``, one per learner and language pair, never
ended. Items are built, graded and counted in SQL (``calibration_level_*``,
``migrations/calibration_level_test.sql``), which reuses the placement's item builders. Python reads the word
list, names the level's vocab ids and turns the counts into what the page shows.

The counts are direct: each is the learner's latest answer to that word. The one estimate is ``known``: right
answers less the lucky guesses four options allow, projected over the words not yet asked. Words are drawn in
random order, so the answered part of a level is a random sample of it.
"""
from __future__ import annotations

import logging
import math
from datetime import datetime, timezone
from typing import Optional

from services import calibration_placement
from services.supabase_factory import get_supabase_admin
from services.vocabulary import knowledge_path, word_lists

logger = logging.getLogger(__name__)

MODE = 'level'
SCOPES = ('new', 'missed')
#: Answers below this are too few to project over a level.
MIN_ASKED_TO_PROJECT = 20
#: A wrong pick among four options is a guess: for every three, one guess was lucky.
LUCKY_PER_WRONG_PICK = 1 / 3
MISSED_PAGE_MAX = 50


class LevelError(Exception):
    """A client-visible failure: ``status`` 400, 404 or 503."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------- word list and session

def word_list_for(language_id: int) -> word_lists.WordList:
    codes = word_lists.LIST_CODES_BY_LANGUAGE.get(int(language_id))
    if not codes:
        raise LevelError('There is no exam word list for this language', 404)
    try:
        word_list = word_lists.default_store().latest(codes[0])
    except word_lists.WordListsUnavailable as exc:
        raise LevelError('The word lists are not available right now', 503) from exc
    if word_list is None:
        raise LevelError('There is no exam word list for this language', 404)
    return word_list


def _level_ids(word_list: word_lists.WordList, level_code: str) -> list[int]:
    if level_code not in word_list.level_codes:
        raise LevelError('Unknown level')
    ids = word_list.level_vocab_ids(word_list.level_codes.index(level_code) + 1)
    if not ids:
        raise LevelError('No word of this level is in the dictionary yet', 404)
    return list(dict.fromkeys(ids))


def _definition_language(language_id: int, preferred: Optional[int]) -> int:
    definition_language_id = calibration_placement.definition_language_for(language_id, preferred)
    if definition_language_id is None:
        raise LevelError('No meanings are available for this language yet', 404)
    return definition_language_id


def _session(user_id: str, language_id: int, definition_language_id: int) -> dict:
    """The learner's level session for this language pair, opened on first use."""
    db = get_supabase_admin()

    def read() -> Optional[dict]:
        rows = (db.table('calibration_sessions').select('*').eq('user_id', user_id).eq('mode', MODE)
                .eq('word_language_id', int(language_id))
                .eq('definition_language_id', int(definition_language_id)).limit(1).execute().data or [])
        return rows[0] if rows else None

    row = read()
    if row:
        return row
    try:
        # bkt_applied_at at creation: the SQL writes each word's evidence as it is
        # completed, and admission to practice only reads sessions that have it.
        rows = db.table('calibration_sessions').insert({
            'user_id': user_id, 'word_language_id': int(language_id),
            'definition_language_id': int(definition_language_id), 'mode': MODE,
            'bkt_applied_at': 'now()',
        }).execute().data or []
    except Exception:
        row = read()                            # another request opened it (unique index)
        if row:
            return row
        raise
    if not rows:
        raise RuntimeError('could not open a level session')
    return rows[0]


def _rpc(name: str, params: dict):
    try:
        return get_supabase_admin().rpc(name, params).execute().data
    except Exception as exc:                    # PostgREST raises on SQL errors
        msg = f"{getattr(exc, 'code', '')} {exc}"
        logger.warning('%s failed: %s', name, msg[:300])
        if 'P0002' in msg:
            raise LevelError('Level test session not found', 404) from exc
        if '22023' in msg:
            raise LevelError('That question is no longer open') from exc
        raise


# ---------------------------------------------------------------- counts

def measure(can: int, asked: int, right: int, idk: int) -> dict:
    """One question kind of one level: the counts, and how many of its ``can`` askable words are known.

    ``known`` corrects for lucky guesses (right - wrong picks / 3). With every askable word asked it is that
    count; before, it is projected from the answers so far with a 95 % margin, and None under
    ``MIN_ASKED_TO_PROJECT`` answers."""
    wrong = max(asked - right - idk, 0)
    out = {'can': can, 'asked': asked, 'right': right, 'idk': idk, 'wrong': wrong,
           'known': None, 'margin': None}
    if not asked or (asked < can and asked < MIN_ASKED_TO_PROJECT):
        return out
    # Per word: right 1, "I don't know" 0, wrong pick -1/3.
    mean = (right - wrong * LUCKY_PER_WRONG_PICK) / asked
    share = min(max(mean, 0.0), 1.0)
    if asked >= can:
        out.update(known=round(share * asked), margin=0)
        return out
    square = (right + wrong * LUCKY_PER_WRONG_PICK ** 2) / asked
    variance = max(square - mean * mean, 0.0) / (asked - 1) * (1 - asked / can)
    out.update(known=round(share * can), margin=math.ceil(1.96 * math.sqrt(variance) * can))
    return out


def _level_row(code: str, total: int, not_in_dictionary: int, row: dict) -> dict:
    n = lambda key: int(row.get(key) or 0)  # noqa: E731
    reading = None
    if n('r_can'):
        reading = measure(n('r_can'), n('r_asked'), n('r_right'), n('r_idk'))
        reading['tone_only'] = n('r_tone')
    return {
        'code': code, 'total': total, 'not_in_dictionary': not_in_dictionary,
        'words': n('words'), 'tested': n('tested'), 'left': n('left'), 'missed': n('missed'),
        'not_askable': n('none'), 'both_right': n('both'),
        'meaning': measure(n('m_can'), n('m_asked'), n('m_right'), n('m_idk')),
        'reading': reading,
    }


def overview(user_id: str, language_id: int, preferred: Optional[int]) -> dict:
    word_list = word_list_for(language_id)
    definition_language_id = _definition_language(language_id, preferred)
    vocab_ids, level_idx = word_list.bucket_arrays()
    rows = _rpc('calibration_level_summary', {
        'p_user_id': user_id, 'p_word_language_id': int(language_id),
        'p_definition_language_id': definition_language_id,
        'p_vocab_ids': vocab_ids, 'p_level_idx': level_idx,
    }) or []
    by_level = {int(r['level_idx']): r for r in rows}
    return {
        'word_language_id': int(language_id),
        'definition_language_id': definition_language_id,
        'list': {'code': word_list.list_code, 'name': word_list.name, 'edition': word_list.edition,
                 'is_official': word_list.is_official, 'attribution': word_list.attribution},
        'levels': [_level_row(code, total, missing, by_level.get(i + 1, {}))
                   for i, (code, (total, missing)) in enumerate(zip(word_list.level_codes, word_list.totals()))],
    }


# ---------------------------------------------------------------- questions

def _since(value: Optional[str]) -> str:
    """The start of a second round: the client's own echoed value, or now."""
    if value is None:
        return datetime.now(timezone.utc).isoformat()
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except (AttributeError, ValueError) as exc:
        raise LevelError('since must be an ISO 8601 time') from exc
    if parsed.tzinfo is None:
        raise LevelError('since must carry a time zone')
    return parsed.isoformat()


def next_item(user_id: str, language_id: int, preferred: Optional[int], level_code: str,
              scope: str = 'new', since: Optional[str] = None) -> dict:
    """``{session_id, item}``, or ``exhausted`` / ``retry``. Scope 'missed' asks again the words last
    answered wrong before ``since``, which the first call returns and the client sends back."""
    if scope not in SCOPES:
        raise LevelError("scope must be 'new' or 'missed'")
    word_list = word_list_for(language_id)
    vocab_ids = _level_ids(word_list, level_code)
    definition_language_id = _definition_language(language_id, preferred)
    session = _session(user_id, language_id, definition_language_id)
    since = _since(since) if scope == 'missed' else None
    out = _rpc('calibration_level_next', {
        'p_user_id': user_id, 'p_session_id': session['id'], 'p_vocab_ids': vocab_ids, 'p_since': since,
    }) or {}
    return {
        'session_id': str(session['id']), 'since': since,
        'item': calibration_placement.in_usual_spelling(out.get('item'), language_id),
        'exhausted': bool(out.get('exhausted')), 'retry': bool(out.get('retry')),
    }


def answer(user_id: str, session_id: str, response_id: int, position: Optional[int],
           latency_ms: Optional[int]) -> dict:
    db = get_supabase_admin()
    rows = (db.table('calibration_sessions').select('word_language_id').eq('id', session_id)
            .eq('user_id', user_id).eq('mode', MODE).limit(1).execute().data or [])
    if not rows:
        raise LevelError('Level test session not found', 404)
    language_id = int(rows[0]['word_language_id'])
    out = _rpc('calibration_level_answer', {
        'p_user_id': user_id, 'p_session_id': session_id, 'p_response_id': response_id,
        'p_position': position, 'p_latency_ms': latency_ms,
    }) or {}
    return {
        'is_correct': bool(out.get('is_correct')), 'kind': out.get('kind'),
        'next_item': calibration_placement.in_usual_spelling(out.get('next_item'), language_id),
        'reveal': calibration_placement.in_usual_spelling(out.get('reveal'), language_id),
    }


def missed_words(user_id: str, language_id: int, preferred: Optional[int], level_code: str,
                 offset: int = 0, limit: int = MISSED_PAGE_MAX) -> dict:
    """The level's words with a wrong latest answer, commonest first."""
    word_list = word_list_for(language_id)
    vocab_ids = _level_ids(word_list, level_code)
    definition_language_id = _definition_language(language_id, preferred)
    out = _rpc('calibration_level_missed', {
        'p_user_id': user_id, 'p_word_language_id': int(language_id),
        'p_definition_language_id': definition_language_id, 'p_vocab_ids': vocab_ids,
        'p_limit': limit, 'p_offset': offset,
    }) or {}
    rows = out.get('rows') or []
    words = {w['vocab_id']: w for w in knowledge_path.dictionary_words(
        get_supabase_admin(), language_id, definition_language_id, [r['vocab_id'] for r in rows])}
    return {
        'total': int(out.get('total') or 0), 'offset': offset,
        'rows': [{**words[r['vocab_id']], 'meaning_missed': r.get('meaning') is False,
                  'reading_missed': r.get('reading') is False}
                 for r in rows if r['vocab_id'] in words],
    }
