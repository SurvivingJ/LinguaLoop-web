"""Shadowing drill: sentence lines, reading aids and clip lookup (TASK-1329, ADR-080).

A shadowing "line" is what the learner hears and repeats in one go: a sentence
of the test, or one chunk of a sentence that is too long to repeat in one
breath. Both the API (routes/tests/shadowing.py) and the clip generator
(scripts/build_sentence_audio.py) build lines with :func:`build_lines`, so a
clip's ``chunk_idx`` and ``text_hash`` mean the same thing on both sides.

Pure functions only: no Flask, no database. See wiki/features/shadowing.tech.md.
"""

from __future__ import annotations

import hashlib
import re
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from services.pinyin_format import numbered_to_marked

# ----------------------------------------------------------------------------
# Line splitting
# ----------------------------------------------------------------------------

#: Longest line, in characters, before a sentence is split into chunks. CJK
#: text carries far more per character than Latin text (median sentence on
#: 2026-12-17: zh 29, ja 31, en 70 characters), so the limits differ.
MAX_LINE_CHARS_CJK = 50
MAX_LINE_CHARS_LATIN = 140

#: Shortest chunk worth hearing on its own; a shorter tail joins its neighbour.
MIN_CHUNK_CHARS_CJK = 8
MIN_CHUNK_CHARS_LATIN = 25

CJK_LANGUAGES = frozenset({'zh', 'ja', 'ko', 'yue'})

# A chunk may end after one of these (the mark stays with the chunk before it).
_BREAK_AFTER = '，、；：,;:—'

# Same terminators as static/js/session/sentences.js clientSplitSentences.
_TERMINATORS = '。！？!?'
_CLIENT_SPLIT_RE = re.compile(
    '[^' + _TERMINATORS + ']+[' + _TERMINATORS + ']+|[^' + _TERMINATORS + ']+$'
)


_LEGACY_CODES = {'cn': 'zh', 'jp': 'ja'}


def normalize_language_code(code) -> str:
    """``dim_languages.language_code`` as the app uses it; the old 'cn' and
    'jp' rows map to 'zh' and 'ja'."""
    code = str(code or '').strip().lower()
    return _LEGACY_CODES.get(code, code)


def is_cjk(language_code: Optional[str]) -> bool:
    return normalize_language_code(language_code) in CJK_LANGUAGES


def _limits(language_code: Optional[str]) -> Tuple[int, int]:
    if is_cjk(language_code):
        return MAX_LINE_CHARS_CJK, MIN_CHUNK_CHARS_CJK
    return MAX_LINE_CHARS_LATIN, MIN_CHUNK_CHARS_LATIN


def split_long_sentence(text: str, language_code: Optional[str]) -> List[Tuple[int, int]]:
    """Half-open ``(start, end)`` spans into ``text``, one per chunk.

    A sentence within the limit is one chunk. A longer one is cut after a
    comma-like mark (``，、；：,;:``), packing as much as fits under the limit
    into each chunk; a piece with no break mark in it stays whole even if it is
    long (a cut mid-phrase is worse to repeat than a long line). A last chunk
    shorter than the minimum joins the one before it. The spans cover the
    whole of ``text``; whitespace at a cut stays on the left chunk and is
    trimmed from both spans.
    """
    text = text or ''
    max_chars, min_chars = _limits(language_code)
    if len(text) <= max_chars:
        return [(0, len(text))] if text else []

    # Candidate cut points: just after a break mark (and any spaces after it).
    cuts = []
    for i, ch in enumerate(text):
        if ch in _BREAK_AFTER:
            j = i + 1
            while j < len(text) and text[j].isspace():
                j += 1
            if 0 < j < len(text):
                cuts.append(j)
    if not cuts:
        return [(0, len(text))]

    spans: List[Tuple[int, int]] = []
    start = 0
    best = None  # the furthest cut that keeps the current chunk within the limit
    for cut in cuts + [len(text)]:
        while cut - start > max_chars:
            if best is None:
                # One phrase longer than the limit with no mark inside it.
                break
            spans.append((start, best))
            start, best = best, None
        if cut - start > max_chars:
            spans.append((start, cut))
            start, best = cut, None
            continue
        best = cut
    if start < len(text):
        spans.append((start, len(text)))

    # A short tail joins the chunk before it.
    if len(spans) > 1 and spans[-1][1] - spans[-1][0] < min_chars:
        tail = spans.pop()
        spans[-1] = (spans[-1][0], tail[1])

    return [_trim(text, s, e) for s, e in spans if text[s:e].strip()]


def _trim(text: str, s: int, e: int) -> Tuple[int, int]:
    while s < e and text[s].isspace():
        s += 1
    while e > s and text[e - 1].isspace():
        e -= 1
    return s, e


def client_split_sentences(transcript: str) -> List[Dict]:
    """Sentence rows from the transcript alone, for a test with no (or stale)
    ``test_sentences`` rows. Mirrors ``clientSplitSentences`` in
    static/js/session/sentences.js: split after 。！？!?, spans trimmed."""
    out = []
    src = transcript or ''
    for m in _CLIENT_SPLIT_RE.finditer(src):
        s, e = _trim(src, m.start(), m.end())
        if s >= e:
            continue
        out.append({
            'id': None, 'idx': len(out), 'char_start': s, 'char_end': e,
            'l2_text': src[s:e],
        })
    return out


def line_text_hash(text: str) -> str:
    """Hash stored with a clip (``test_sentence_audio.text_hash``): the first
    32 hex digits of sha256 over the line's UTF-8 text."""
    return hashlib.sha256((text or '').encode('utf-8')).hexdigest()[:32]


def build_lines(sentences: Sequence[Dict], language_code: Optional[str]) -> List[Dict]:
    """Flatten sentence rows into shadowing lines.

    ``sentences``: dicts with ``idx``, ``l2_text``, ``char_start`` and
    optionally ``id`` (the ``test_sentences`` id; None for a client split).
    Each line: ``sentence_id``, ``sentence_idx``, ``chunk_idx``,
    ``chunk_count``, ``text``, ``char_start``, ``char_end`` (into the
    transcript), ``text_hash``.
    """
    lines = []
    for row in sentences:
        text = row.get('l2_text') or ''
        base = int(row.get('char_start') or 0)
        spans = split_long_sentence(text, language_code)
        for k, (s, e) in enumerate(spans):
            piece = text[s:e]
            lines.append({
                'sentence_id': row.get('id'),
                'sentence_idx': row.get('idx'),
                'chunk_idx': k,
                'chunk_count': len(spans),
                'text': piece,
                'char_start': base + s,
                'char_end': base + e,
                'text_hash': line_text_hash(piece),
            })
    return lines


# ----------------------------------------------------------------------------
# Reading aids (pinyin over Chinese, furigana over Japanese)
# ----------------------------------------------------------------------------
#
# A reading is a list of tokens over one line: {"t": "plain text"} or
# {"b": "base", "r": "reading"}. Joining every token's t / b gives the line's
# text exactly; anything that cannot be aligned with the transcript gives None
# and the page shows the line without a reading aid.

Annot = Tuple[int, int, Optional[str]]  # (start, end, reading or None)


def align_pinyin(transcript: str, payload) -> Optional[List[Annot]]:
    """``tests.pinyin_payload`` (one entry per character: ``char``,
    ``pinyin_text``, ``base_tone``, ``is_punctuation``) aligned with the
    transcript: one ``(pos, pos + 1, marked pinyin)`` per Chinese character.
    Characters the payload skips (spaces, line breaks) get no reading. None
    when the payload does not match the transcript."""
    if not isinstance(payload, list) or not transcript:
        return None
    out: List[Annot] = []
    pos = 0
    n = len(transcript)
    for entry in payload:
        if not isinstance(entry, dict):
            return None
        ch = entry.get('char') or ''
        if not ch:
            continue
        # Skip transcript characters the payload has no entry for (whitespace,
        # at most a few others) before giving up on the alignment.
        skipped = 0
        while pos < n and not transcript.startswith(ch, pos):
            if not transcript[pos].isspace():
                skipped += 1
                if skipped > 2:
                    return None
            pos += 1
        if pos >= n:
            return None
        end = pos + len(ch)
        syllable = (entry.get('pinyin_text') or '').strip()
        if syllable and not entry.get('is_punctuation'):
            # Dictionary (citation) tone, as textbooks print pinyin; the
            # sandhi tone is what is said, and the audio carries that.
            tone = entry.get('base_tone') or entry.get('context_tone') or 5
            try:
                tone = int(tone)
            except (TypeError, ValueError):
                tone = 5
            marked = numbered_to_marked(f'{syllable}{tone if 1 <= tone <= 5 else 5}')
            out.append((pos, end, marked or syllable))
        pos = end
    return out


def _furigana_pieces(tok) -> List[Tuple[str, Optional[str]]]:
    """A furigana token as ``(text, rt)`` pieces. A ruby token with segments
    gives one piece per segment, so okurigana stay plain: 近ごろ is 近 (ちか)
    then ごろ, not ちか over the whole word."""
    if not isinstance(tok, dict):
        return []
    if tok.get('kind') == 'ruby':
        segs = tok.get('segments')
        if isinstance(segs, list) and segs:
            return [
                (str(sg.get('base') or ''), str(sg.get('rt') or '') or None)
                for sg in segs if isinstance(sg, dict)
            ]
        return [(str(tok.get('base') or ''), str(tok.get('rt') or '') or None)]
    return [(str(tok.get('text') or ''), None)]


def align_furigana(transcript: str, payload) -> Optional[List[Annot]]:
    """``tests.furigana_payload['transcript']`` (tokens ``{kind: plain, text}``
    or ``{kind: ruby, base, rt | segments}``) aligned with the transcript: one
    ``(start, end, rt)`` per ruby token. None when the tokens do not match."""
    tokens = payload.get('transcript') if isinstance(payload, dict) else None
    if not isinstance(tokens, list) or not transcript:
        return None
    out: List[Annot] = []
    pos = 0
    n = len(transcript)
    for tok in tokens:
        pieces = _furigana_pieces(tok)
        text = ''.join(piece for piece, _ in pieces)
        if not text:
            continue
        if not transcript.startswith(text, pos):
            if text.isspace():  # a separator the tokenizer added
                continue
            while pos < n and transcript[pos].isspace():
                pos += 1
            if not transcript.startswith(text, pos):
                return None
        for piece, rt in pieces:
            if rt and piece:
                out.append((pos, pos + len(piece), rt))
            pos += len(piece)
    return out


def reading_for_span(transcript: str, annots: Iterable[Annot], start: int, end: int):
    """Reading tokens for ``transcript[start:end]`` from aligned annotations.
    An annotation that crosses the span's edge is left out (its text shows
    plain)."""
    tokens: List[Dict] = []
    pos = start
    for a_s, a_e, rt in annots:
        if a_e <= start or a_s >= end:
            continue
        if a_s < start or a_e > end or not rt:
            continue
        if a_s > pos:
            tokens.append({'t': transcript[pos:a_s]})
        tokens.append({'b': transcript[a_s:a_e], 'r': rt})
        pos = a_e
    if pos < end:
        tokens.append({'t': transcript[pos:end]})
    # Merge neighbouring plain runs.
    merged: List[Dict] = []
    for tok in tokens:
        if 't' in tok and merged and 't' in merged[-1]:
            merged[-1] = {'t': merged[-1]['t'] + tok['t']}
        else:
            merged.append(tok)
    return merged


def reading_annotations(language_code: Optional[str], transcript: str,
                        pinyin_payload=None, furigana_payload=None) -> Optional[List[Annot]]:
    """The test's reading aid aligned with its transcript, or None (no aid
    for this language, no payload, or a payload that does not line up)."""
    code = normalize_language_code(language_code)
    if code == 'zh':
        return align_pinyin(transcript, pinyin_payload)
    if code == 'ja':
        return align_furigana(transcript, furigana_payload)
    return None


# ----------------------------------------------------------------------------
# Clips
# ----------------------------------------------------------------------------

def speed_key(speed) -> str:
    """``1.0`` -> ``'1'``, ``0.75`` -> ``'0.75'`` (JSON object keys)."""
    return f'{float(speed):g}'


def attach_clips(lines: List[Dict], clip_rows: Iterable[Dict]) -> int:
    """Put each fresh clip on its line as ``clips[speed_key] = {url,
    duration_ms}``. A clip whose ``text_hash`` differs from the line's is
    stale and left out. Every line gets a ``clips`` dict (possibly empty).
    Returns the number of lines with a natural-speed (1.0) clip."""
    by_key: Dict[Tuple, Dict] = {}
    for line in lines:
        line['clips'] = {}
        if line.get('sentence_id') is not None:
            by_key[(line['sentence_id'], line['chunk_idx'])] = line
    for row in clip_rows or []:
        line = by_key.get((row.get('sentence_id'), row.get('chunk_idx') or 0))
        if not line or row.get('text_hash') != line['text_hash']:
            continue
        url = row.get('audio_url')
        if not url:
            continue
        line['clips'][speed_key(row.get('speed') or 1.0)] = {
            'url': url,
            'duration_ms': row.get('duration_ms'),
        }
    return sum(1 for line in lines if '1' in line['clips'])
