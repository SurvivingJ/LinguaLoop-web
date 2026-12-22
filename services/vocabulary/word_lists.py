"""Exam word lists (HSK, JLPT): immutable JSON files in the private Storage bucket.

wiki/features/knowledge-report.tech.md §5.2 (file format) and §8 (reader); ADR-054. One folder per
list, ``word-lists/<list_code>/v<N>.json`` in bucket ``reference-data``; the reader serves the
highest ``N``. ``scripts/build_word_lists.py`` builds and uploads the files; this module only reads.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from dataclasses import dataclass
from typing import Any, Optional

from config import Config
from services.exercise_content.backends import SupabaseStorageBackend

logger = logging.getLogger(__name__)

BUCKET = 'reference-data'
FOLDER = 'word-lists'
SCHEMA = 1
LIST_CODES_BY_LANGUAGE = {1: ('hsk30_2025',), 3: ('jlpt_waller',)}
RECHECK_S = 21600
RETRY_AFTER_FAILURE_S = 300          # also how soon a list with no file yet is looked for again
HTTP_TIMEOUT_S = 2.0

_CODE = re.compile(r'^[a-z0-9_]{3,40}$')
_VERSION = re.compile(r'^v([1-9][0-9]*)\.json$')
_TEXT_FIELDS = ('list_code', 'name', 'edition', 'source_url', 'source_sha256', 'licence',
                'attribution', 'built_at')


class WordListsUnavailable(Exception):
    """Storage could not be read (or holds an invalid file) and nothing is cached."""


def language_of(list_code: str) -> Optional[int]:
    """The language a list code is registered for, or None."""
    for language_id, codes in LIST_CODES_BY_LANGUAGE.items():
        if list_code in codes:
            return language_id
    return None


def folder_of(list_code: str) -> str:
    if language_of(list_code) is None or not _CODE.match(list_code):
        raise ValueError(f'unknown word list {list_code!r}')
    return f'{FOLDER}/{list_code}'


def path_of(list_code: str, version: int) -> str:
    return f'{folder_of(list_code)}/v{int(version)}.json'


def latest_version(backend, list_code: str) -> int:
    """The highest ``v<N>.json`` in the list's folder, as a number; 0 when there is none."""
    best = 0
    for obj in backend.list(folder_of(list_code)):
        match = _VERSION.match(obj.path.rsplit('/', 1)[-1])
        if match:
            best = max(best, int(match.group(1)))
    return best


def validate_word_list(doc: Any, list_code: str) -> None:
    """Raise ValueError unless ``doc`` is a schema-1 file for ``list_code`` (builder and reader)."""
    if not isinstance(doc, dict) or doc.get('schema') != SCHEMA:
        raise ValueError('not a schema 1 word list')
    for name in _TEXT_FIELDS:
        if not isinstance(doc.get(name), str) or not doc[name]:
            raise ValueError(f'{name} must be a non-empty string')
    if doc['list_code'] != list_code or doc.get('language_id') != language_of(list_code):
        raise ValueError('list_code or language_id does not match the folder')
    if not isinstance(doc.get('is_official'), bool) or not isinstance(doc.get('allow_export'), bool):
        raise ValueError('is_official and allow_export must be booleans')
    levels = doc.get('level_codes')
    if not isinstance(levels, list) or not levels or not all(isinstance(x, str) and x for x in levels):
        raise ValueError('level_codes must be a list of strings')
    entries = doc.get('entries')
    if not isinstance(entries, list) or not entries:
        raise ValueError('entries must be a non-empty list')
    for i, entry in enumerate(entries):
        if not isinstance(entry, list) or len(entry) != 5:
            raise ValueError(f'entry {i}: not [level_idx, form, reading, vocab_id, match_kind]')
        level, form, reading, vocab_id, kind = entry
        if type(level) is not int or not 1 <= level <= len(levels):
            raise ValueError(f'entry {i}: level_idx out of range')
        if not isinstance(form, str) or not form or not (reading is None or isinstance(reading, str)):
            raise ValueError(f'entry {i}: bad form or reading')
        if not (vocab_id is None or type(vocab_id) is int) or (vocab_id is None) != (kind is None):
            raise ValueError(f'entry {i}: match_kind goes with vocab_id')


@dataclass(frozen=True)
class WordList:
    list_code: str
    version: int
    language_id: int
    name: str
    edition: str
    is_official: bool
    level_codes: tuple
    attribution: str
    allow_export: bool
    built_at: str
    entries: tuple                      # ((level_idx, form, reading, vocab_id, match_kind), ...)

    @classmethod
    def from_doc(cls, doc: dict, list_code: str, version: int) -> 'WordList':
        validate_word_list(doc, list_code)
        return cls(list_code=list_code, version=version, language_id=doc['language_id'],
                   name=doc['name'], edition=doc['edition'], is_official=doc['is_official'],
                   level_codes=tuple(doc['level_codes']), attribution=doc['attribution'],
                   allow_export=doc['allow_export'], built_at=doc['built_at'],
                   entries=tuple(tuple(e) for e in doc['entries']))

    def bucket_arrays(self) -> tuple[list[int], list[int]]:
        """Parallel ``(vocab_ids, level_idx)`` of the entries that are in the dictionary."""
        matched = [(e[3], e[0]) for e in self.entries if e[3] is not None]
        return [v for v, _ in matched], [level for _, level in matched]

    def totals(self) -> list[tuple[int, int]]:
        """Per level, in ``level_codes`` order: ``(items, not_in_dictionary)``."""
        items = [0] * len(self.level_codes)
        missing = [0] * len(self.level_codes)
        for level, _, _, vocab_id, _ in self.entries:
            items[level - 1] += 1
            if vocab_id is None:
                missing[level - 1] += 1
        return list(zip(items, missing))

    def level_vocab_ids(self, level_idx: int) -> list[int]:
        """The level's in-dictionary vocab ids, one per entry, in file order (most common first)."""
        return [e[3] for e in self.entries if e[0] == level_idx and e[3] is not None]


class WordListStore:
    """Per-process cache over one backend. Thread-safe; a Storage failure serves the cached file."""

    def __init__(self, backend, *, clock=time.monotonic):
        self.backend = backend
        self._clock = clock
        self._lock = threading.Lock()
        self._state: dict[str, tuple[float, Optional[WordList], bool]] = {}  # next check, list, failed

    def latest(self, list_code: str) -> Optional[WordList]:
        """The newest file of ``list_code``; None when none is uploaded yet."""
        with self._lock:
            now = self._clock()
            next_check, cached, failed = self._state.get(list_code, (0.0, None, False))
            if now >= next_check:
                try:
                    cached = self._read(list_code, cached)
                    next_check = now + (RECHECK_S if cached else RETRY_AFTER_FAILURE_S)
                    failed = False
                except Exception as exc:
                    logger.warning('word_lists_recheck_failed list=%s (%s)', list_code, exc)
                    next_check, failed = now + RETRY_AFTER_FAILURE_S, True
                self._state[list_code] = (next_check, cached, failed)
            if cached is None and failed:
                raise WordListsUnavailable(list_code)
            return cached

    def _read(self, list_code: str, cached: Optional[WordList]) -> Optional[WordList]:
        version = latest_version(self.backend, list_code)
        if version == 0:
            return None
        if cached is not None and cached.version == version:
            return cached
        data = self.backend.get(path_of(list_code, version))
        if data is None:
            raise ValueError(f'v{version} was listed but is missing')
        return WordList.from_doc(json.loads(data), list_code, version)


_default: Optional[WordListStore] = None
_default_lock = threading.Lock()


def storage_backend() -> SupabaseStorageBackend:
    return SupabaseStorageBackend(Config.SUPABASE_URL, Config.SUPABASE_SERVICE_ROLE_KEY,
                                  bucket=BUCKET, http_timeout_s=HTTP_TIMEOUT_S)


def default_store() -> WordListStore:
    global _default
    with _default_lock:
        if _default is None:
            _default = WordListStore(storage_backend())
        return _default


def set_default_store(store: Optional[WordListStore]) -> None:
    """Install a store (tests); None rebuilds the Storage one on next use."""
    global _default
    with _default_lock:
        _default = store
