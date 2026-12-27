"""Root garden: the learner's words as one tree, grouped by root (ADR-081).

For Chinese and Japanese a word's roots are the Kangxi radicals of its Han characters
(``dim_character_components.radical``, stored as the Kangxi radical code points U+2F00-U+2FD5;
NFKC turns them into the ordinary character, 水 for ⽔). A two-character word sits on both of
its roots. Words written only in kana have no root and stay off the tree (counted in
``rootless``). Alphabet languages have no characters to group by; they return
``supported: False`` until word stems are added.

Each word carries its stage, taken from ``user_vocabulary_knowledge.status``:
K known (full bloom), P probably known (opening), L learning (bud), E encountered (closed
bud), U not known yet (leaf bud).

Read only.
"""

from __future__ import annotations

import logging
import unicodedata
from typing import Any, Dict, List, Optional

from services.vocabulary.usual_spelling import shown

logger = logging.getLogger(__name__)

CJK_LANGUAGE_IDS = {1, 3}
ZH, JA = 1, 3
STAGE = {'known': 'K', 'probably_known': 'P', 'learning': 'L', 'encountered': 'E', 'unknown': 'U'}
STAGE_ORDER = 'KPLEU'
_WORD_LIMIT = 5000
_CHUNK = 200

# The form a radical takes as part of a character, where it differs: shown beside the
# full form so 河 visibly sits on 氵. (zh, ja) where the two scripts differ.
VARIANT = {
    '水': ('氵', '氵'), '手': ('扌', '扌'), '心': ('忄', '忄'), '人': ('亻', '亻'),
    '刀': ('刂', '刂'), '火': ('灬', '灬'), '犬': ('犭', '犭'), '艸': ('艹', '艹'),
    '辵': ('辶', '辶'), '示': ('礻', '礻'), '衣': ('衤', '衤'), '阜': ('阝', '阝'),
    '邑': ('阝', '阝'), '玉': ('王', '王'), '竹': ('⺮', '⺮'), '言': ('讠', '訁'),
    '金': ('钅', '釒'), '食': ('饣', '飠'), '糸': ('纟', '糹'), '网': ('罒', '罒'),
    '肉': ('月', '月'), '攴': ('攵', '攵'), '牛': ('牜', '牜'), '足': ('⻊', '⻊'),
}


def _is_han(ch: str) -> bool:
    try:
        name = unicodedata.name(ch)
    except ValueError:
        return False
    return name.startswith('CJK UNIFIED IDEOGRAPH') or name.startswith('CJK COMPATIBILITY IDEOGRAPH')


def radical_entry(code_point: str) -> Optional[Dict[str, str]]:
    """{'key', 'main', 'gloss'} for a stored radical (a Kangxi radical code point, or the
    plain character): main is the ordinary character, gloss its English name ("water")."""
    if not code_point:
        return None
    raw = code_point.strip()[:1]
    if not raw:
        return None
    main = unicodedata.normalize('NFKC', raw)
    gloss = ''
    try:
        name = unicodedata.name(raw)
        if name.startswith('KANGXI RADICAL '):
            gloss = name[len('KANGXI RADICAL '):].lower()
    except ValueError:
        pass
    return {'key': main, 'main': main, 'gloss': gloss}


def _chunks(items: List[Any]):
    for i in range(0, len(items), _CHUNK):
        yield items[i:i + _CHUNK]


def _knowledge(db, user_id: str, language_id: int) -> List[Dict[str, Any]]:
    return (db.table('user_vocabulary_knowledge')
            .select('sense_id, status, p_known')
            .eq('user_id', user_id).eq('language_id', language_id)
            .limit(_WORD_LIMIT).execute().data or [])


def _senses(db, sense_ids: List[int], language_id: int) -> Dict[int, Dict[str, Any]]:
    out: Dict[int, Dict[str, Any]] = {}
    for part in _chunks(sense_ids):
        rows = (db.table('dim_word_senses')
                .select('id, definition, pronunciation, dim_vocabulary!inner(lemma, reading)')
                .in_('id', part).execute().data or [])
        for r in rows:
            voc = r.get('dim_vocabulary') or {}
            if isinstance(voc, list):
                voc = voc[0] if voc else {}
            out[int(r['id'])] = {
                'lemma': shown(voc.get('lemma'), language_id),
                'reading': voc.get('reading') or r.get('pronunciation') or '',
                'definition': r.get('definition') or '',
            }
    return out


def _radicals(db, chars: List[str]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for part in _chunks(sorted(set(chars))):
        rows = (db.table('dim_character_components').select('character, radical')
                .in_('character', part).execute().data or [])
        for r in rows:
            if r.get('character') and r.get('radical'):
                out[r['character']] = r['radical']
    return out


def build_tree(db, user_id: str, language_id: int) -> Dict[str, Any]:
    """The learner's tree.

    Returns {'supported', 'language_id', 'words': [{'id', 'w', 'rd', 'd', 'st', 'p'}],
    'roots': [{'key', 'main', 'alt', 'gloss', 'words': [word index, ...]}] (biggest and
    most in bloom first; within a root, the words most in bloom first), 'rootless'}.
    """
    if language_id not in CJK_LANGUAGE_IDS:
        return {'supported': False, 'language_id': language_id, 'words': [], 'roots': [],
                'rootless': 0}

    know = _knowledge(db, user_id, language_id)
    senses = _senses(db, sorted({int(k['sense_id']) for k in know if k.get('sense_id')}), language_id)

    # One entry per written word: several senses of 生 are one blossom, at its best stage.
    by_lemma: Dict[str, Dict[str, Any]] = {}
    for k in know:
        s = senses.get(int(k['sense_id'])) if k.get('sense_id') else None
        if not s or not s.get('lemma'):
            continue
        st = STAGE.get(k.get('status') or '', 'U')
        p = round(float(k.get('p_known') or 0) * 100)
        cur = by_lemma.get(s['lemma'])
        better = cur is None or STAGE_ORDER.index(st) < STAGE_ORDER.index(cur['st']) or (
            st == cur['st'] and p > cur['p'])
        if better:
            by_lemma[s['lemma']] = {'id': int(k['sense_id']), 'w': s['lemma'], 'rd': s['reading'],
                                    'd': s['definition'], 'st': st, 'p': p}

    words = sorted(by_lemma.values(), key=lambda w: (STAGE_ORDER.index(w['st']), -w['p'], w['w']))
    han = [ch for w in words for ch in w['w'] if _is_han(ch)]
    rad_of = _radicals(db, han)

    alt_ix = 0 if language_id == ZH else 1
    roots: Dict[str, Dict[str, Any]] = {}
    rootless = 0
    for i, w in enumerate(words):
        keys = []
        for ch in w['w']:
            if not _is_han(ch):
                continue
            entry = radical_entry(rad_of.get(ch, ''))
            if entry and entry['key'] not in keys:
                keys.append(entry['key'])
                if entry['key'] not in roots:
                    variant = VARIANT.get(entry['main'])
                    roots[entry['key']] = {**entry, 'alt': variant[alt_ix] if variant else '',
                                           'words': []}
        if not keys:
            rootless += 1
        for key in keys:
            roots[key]['words'].append(i)

    def score(r):
        in_bloom = sum(1 for i in r['words'] if words[i]['st'] in 'KP')
        return (-(len(r['words']) * 10 + in_bloom), r['main'])

    ordered = sorted(roots.values(), key=score)
    return {'supported': True, 'language_id': language_id, 'words': words, 'roots': ordered,
            'rootless': rootless}
