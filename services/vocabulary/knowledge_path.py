"""The reads behind the goal-path cards of "My vocabulary" below the summary.

wiki/features/knowledge-report.tech.md §6.2: the words of one exam-list level, activity (direct
checks and the rated-known trend), words missed recently and tests to read next. Word states come
from ``knowledge_report_words``, the same rows the summary counts, so a level's tiles agree with
its numbers. Every RPC receives ``p_user_id`` from the caller.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Mapping, Optional

from services import prestudy
from services.concurrency import read_chunks
from services.optional_rpc import call_bundle
from services.vocabulary import knowledge_report
from services.vocabulary.gloss_lookup import get_user_definition_language_id
from services.vocabulary.usual_spelling import shown
from services.vocabulary.word_lists import WordList

logger = logging.getLogger(__name__)

WORDS_RPC = 'knowledge_report_words'
ACTIVITY_RPC = 'knowledge_report_activity'
ACTIVITY_DAYS = 91                   # 13 weeks
LEVEL_BUCKETS = ('unseen', 'seen', 'known', 'missed')
MAX_LEVEL_PAGE = 50                  # also the most "Add to practice" sends (word-list submit cap)
MISSED_SHOWN = 3
READ_NEXT_SHOWN = 3
_PAGE_ROWS = 1000
_MAX_PAGES = 20


class ReportUnavailable(Exception):
    """A report RPC is missing or failed; the route answers 503."""


def _words_rpc(db, user_id: str, language_id: int, definition_language_id: int, filters: dict,
               *, sort: str = 'id', limit: int = _PAGE_ROWS, cursor=None) -> dict:
    data = call_bundle(db, WORDS_RPC, {
        'p_user_id': user_id, 'p_language_id': int(language_id),
        'p_definition_language_id': definition_language_id, 'p_filters': filters,
        'p_sort': sort, 'p_cursor': cursor, 'p_limit': limit})
    if data is None:
        raise ReportUnavailable(WORDS_RPC)
    return data


def _states(db, user_id: str, language_id: int, definition_language_id: int,
            vocab_ids: list[int]) -> dict[int, dict]:
    """The learner's rank-1 row for each of ``vocab_ids`` they have evidence on."""
    out: dict[int, dict] = {}
    cursor = None
    for _ in range(_MAX_PAGES):
        data = _words_rpc(db, user_id, language_id, definition_language_id,
                          {'vocab_ids': vocab_ids}, cursor=cursor)
        for row in data.get('rows') or []:
            out[row['vocab_id']] = row
        cursor = data.get('next_cursor')
        if not cursor:
            break
    return out


def rated_known(row: Mapping) -> bool:
    """Report tech §2.4 on a words-RPC row. ``state`` is 'missed_last' when the latest answer was
    wrong, even for a rated-known word, so that case is re-derived from the counts."""
    if row.get('state') == 'rated_known':
        return True
    return (row.get('state') == 'missed_last' and bool(row.get('app_rates_known'))
            and (row.get('checks_correct') or 0) > (row.get('checks_wrong') or 0))


def _reading(language_id: int, reading: Optional[str], pronunciation: Optional[str]) -> Optional[str]:
    """Pinyin without its tone-number suffix for Chinese, kana for Japanese."""
    if int(language_id) == 1:
        return (pronunciation or '').split(' (')[0] or None
    return reading or None


def _word(language_id: int, row: Mapping) -> dict:
    return {'vocab_id': row['vocab_id'], 'word': shown(row.get('lemma'), language_id), 'gloss': row.get('gloss'),
            'reading': _reading(language_id, row.get('reading'), row.get('pronunciation'))}


def dictionary_words(db, language_id: int, definition_language_id: int, vocab_ids: list[int]) -> list[dict]:
    """Words the learner has no row for, read from the dictionary, in the given order."""
    if not vocab_ids:
        return []
    lemmas = {r['id']: r for r in (db.table('dim_vocabulary').select('id, lemma, reading')
                                   .in_('id', vocab_ids).execute().data or [])}
    senses = (db.table('dim_word_senses')
              .select('id, vocab_id, definition, definition_language_id, definition_level, pronunciation')
              .in_('vocab_id', vocab_ids).eq('sense_rank', 1)
              .in_('definition_language_id', sorted({definition_language_id, int(language_id)}))
              .order('id').limit(_PAGE_ROWS).execute().data) or []
    gloss: dict[int, tuple[int, str]] = {}
    pronunciation: dict[int, str] = {}
    for s in senses:
        v = s['vocab_id']
        if s.get('definition_language_id') == int(language_id) and s.get('pronunciation'):
            pronunciation.setdefault(v, s['pronunciation'])
        # The learner's definition language first, its 'simple' row before 'standard'.
        rank = ((0 if s.get('definition_language_id') == definition_language_id else 2)
                + (0 if s.get('definition_level') == 'simple' else 1))
        if s.get('definition') and (v not in gloss or rank < gloss[v][0]):
            gloss[v] = (rank, s['definition'])
    return [{'vocab_id': v, 'word': shown(lemmas[v]['lemma'], language_id), 'gloss': gloss.get(v, (0, None))[1],
             'reading': _reading(language_id, lemmas[v].get('reading'), pronunciation.get(v))}
            for v in vocab_ids if v in lemmas]


def level_words(db, user_id: str, word_list: WordList, level_idx: int, bucket: Optional[str],
                offset: int, limit: int) -> dict:
    """One page of a level's words in one bucket, with the count of every bucket. ``bucket`` None
    picks the first non-empty one. Counts are per list entry, like the summary's."""
    language_id = word_list.language_id
    definition_language_id = get_user_definition_language_id(db, user_id)
    ids = word_list.level_vocab_ids(level_idx)
    unique = list(dict.fromkeys(ids))
    states = _states(db, user_id, language_id, definition_language_id, unique)

    def buckets_of(vocab_id: int) -> list[str]:
        row = states.get(vocab_id)
        if row is None:
            return ['unseen']
        names = ['known' if rated_known(row) else 'seen']
        return names + ['missed'] if row.get('missed_recent') else names

    counts = dict.fromkeys(LEVEL_BUCKETS, 0)
    for vocab_id in ids:
        for name in buckets_of(vocab_id):
            counts[name] += 1
    if bucket is None:
        bucket = next((b for b in LEVEL_BUCKETS if counts[b]), 'unseen')
    members = [v for v in unique if bucket in buckets_of(v)]
    page = members[offset:offset + limit]
    if bucket == 'unseen':
        rows = dictionary_words(db, language_id, definition_language_id, page)
    else:
        rows = [_word(language_id, states[v]) for v in page]
    return {'bucket': bucket, 'counts': counts, 'total': len(members), 'offset': offset, 'rows': rows}


def missed_words(db, user_id: str, language_id: int) -> dict:
    """The words missed most often among those whose latest answer (90 days) was wrong."""
    definition_language_id = get_user_definition_language_id(db, user_id)
    data = _words_rpc(db, user_id, language_id, definition_language_id, {'missed_recent': True},
                      sort='missed', limit=MISSED_SHOWN)
    rows = [{**_word(language_id, r), 'misses': r.get('misses_90') or 0,
             'family': (r.get('last_direct') or {}).get('family')} for r in data.get('rows') or []]
    return {'total': data.get('matching') or 0, 'rows': rows}


def activity(db, user_id: str, language_id: int, *, now: Optional[datetime] = None) -> dict:
    """``{hours: [[utc_hour, checks, wrong]], rated: [[date, rated_known_words]]}`` for 13 weeks."""
    today = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).date()
    data = call_bundle(db, ACTIVITY_RPC, {'p_user_id': user_id, 'p_language_id': int(language_id),
                                          'p_days': ACTIVITY_DAYS})
    if data is None:
        raise ReportUnavailable(ACTIVITY_RPC)
    cut = (today - timedelta(days=ACTIVITY_DAYS - 1)).isoformat()
    rated = [[str(r['snapshot_date'])[:10], r['rated_known_words']]
             for r in knowledge_report.load_snapshots(db, user_id, language_id, today)
             if str(r.get('snapshot_date'))[:10] >= cut and r.get('rated_known_words') is not None]
    return {'hours': data.get('hours') or [], 'rated': rated}


def read_next(db, user_id: str, language_id: int) -> list[dict]:
    """The top recommended reading/listening tests, each with how many of its key words the learner
    has rated known, has seen, and has not met."""
    try:
        recommended = db.rpc('get_recommended_tests', {
            'p_user_id': user_id, 'p_language_id': int(language_id)}).execute().data or []
    except Exception as exc:
        logger.info('knowledge read-next: get_recommended_tests failed (%s)', exc)
        raise ReportUnavailable('get_recommended_tests') from exc
    picked: dict[str, str] = {}
    for row in recommended:
        if (isinstance(row, Mapping) and row.get('test_id')
                and row.get('test_type') in prestudy.PRESTUDY_TEST_TYPES):
            picked.setdefault(str(row['test_id']), row['test_type'])
        if len(picked) == READ_NEXT_SHOWN:
            break
    if not picked:
        return []
    tests = {str(t['id']): t for t in (db.table('tests')
                                       .select('id, slug, title, difficulty, vocab_sense_ids')
                                       .in_('id', list(picked)).execute().data or [])}
    sense_ids = sorted({s for t in tests.values() for s in t.get('vocab_sense_ids') or []})
    vocab_of = {r['id']: r['vocab_id'] for r in read_chunks(
        lambda chunk: (db.table('dim_word_senses').select('id, vocab_id')
                       .in_('id', chunk).execute().data or []), sense_ids)}
    states = {}
    if vocab_of:
        states = _states(db, user_id, language_id, get_user_definition_language_id(db, user_id),
                         sorted(set(vocab_of.values())))
    out = []
    for test_id, test_type in picked.items():
        test = tests.get(test_id)
        words = {vocab_of[s] for s in (test or {}).get('vocab_sense_ids') or [] if s in vocab_of}
        if not words:
            continue
        known = sum(1 for v in words if v in states and rated_known(states[v]))
        seen = sum(1 for v in words if v in states) - known
        out.append({'slug': test.get('slug'), 'title': test.get('title'), 'test_type': test_type,
                    'difficulty': test.get('difficulty'), 'total': len(words), 'known': known,
                    'seen': seen, 'new': len(words) - known - seen})
    return out
