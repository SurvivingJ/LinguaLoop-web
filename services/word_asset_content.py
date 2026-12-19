"""word_assets.content in Supabase Storage, one file per sense (ADR-080, TASK-1217).

The asset JSON of a sense (all its asset types) lives in one immutable,
content-addressed file in the private bucket ``WORD_ASSET_CONTENT_BUCKET``
(default ``word-asset-content``)::

    {lang_code}/{sense_id}.{sha256[:16]}.json      body: {asset_type: content, ...}

Each row keeps ``content_path`` (the file) and, once the inline copy is cleared,
``content = NULL``. One file per sense, not per row, because every Storage
object costs a ``storage.objects`` row (~600 B) in the same database:
97k per-row files would spend most of what the move saves.

``WORD_ASSET_CONTENT_MODE`` walks the rollout:

``off``   (default) the migration is not applied: no ``content_path`` column is
          read or written; behaviour is exactly as before.
``read``  the migration is applied: readers also select ``content_path`` and
          fill ``content`` from Storage where it is NULL; writers still write
          inline and clear ``content_path`` (inline content always wins).
``write`` new and regenerated assets go to Storage: the sense's file is
          rewritten with the new asset and every row of the sense points at it.

Readers: ``columns()`` for the select list, then ``hydrate(rows)``. Writers:
``row_fields(db, sense_id, language_id, asset_type, content)`` gives the fields
to put on the row. Files are never overwritten or deleted here; superseded
files are left for ``scripts/backfill_word_asset_content.py --orphans``.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from typing import Iterable, Optional

from config import Config
from services import language_registry

logger = logging.getLogger(__name__)

MODES = ('off', 'read', 'write')
TABLE = 'word_assets'
_CACHE_MAX = 512          # files (one per sense); immutable, so never stale
_WORKERS = 8


class WordAssetContentError(Exception):
    """A file a row points at is missing, unreadable or does not match its hash."""


def mode() -> str:
    m = (os.environ.get('WORD_ASSET_CONTENT_MODE')
         or getattr(Config, 'WORD_ASSET_CONTENT_MODE', None) or 'off').strip().lower()
    return m if m in MODES else 'off'


def columns(base: str) -> str:
    """``base`` (a select list naming ``content``) plus ``content_path`` once the column exists."""
    return base if mode() == 'off' else f'{base}, content_path'


# ---------------------------------------------------------------------------
# Encoding and paths
# ---------------------------------------------------------------------------

def encode(bundle: dict) -> bytes:
    """Canonical JSON: the same bundle always gives the same bytes (and path)."""
    return json.dumps(bundle, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


def path_for(language_id: int, sense_id: int, data: bytes) -> str:
    lang = language_registry.code_of(int(language_id), default=str(int(language_id)),
                                     include_planned=True)
    return f'{lang}/{int(sense_id)}.{hashlib.sha256(data).hexdigest()[:16]}.json'


def _hash_of(path: str) -> str:
    return path.rsplit('/', 1)[-1].split('.')[1]


# ---------------------------------------------------------------------------
# Backend (the ADR-049 Storage REST backend, on this bucket)
# ---------------------------------------------------------------------------

_backend = None
_lock = threading.Lock()
_cache: 'OrderedDict[str, dict]' = OrderedDict()
_executor: Optional[ThreadPoolExecutor] = None


def backend():
    global _backend
    with _lock:
        if _backend is None:
            from services.exercise_content.backends import SupabaseStorageBackend
            _backend = SupabaseStorageBackend(
                getattr(Config, 'SUPABASE_URL', None),
                getattr(Config, 'SUPABASE_SERVICE_ROLE_KEY', None),
                getattr(Config, 'WORD_ASSET_CONTENT_BUCKET', None) or 'word-asset-content',
                http_timeout_s=5.0,
            )
        return _backend


def set_backend(b) -> None:
    """Install a backend (tests: ``InMemoryBackend``); None rebuilds from Config."""
    global _backend
    with _lock:
        _backend = b
        _cache.clear()


def _pool() -> ThreadPoolExecutor:
    global _executor
    with _lock:
        if _executor is None:
            _executor = ThreadPoolExecutor(max_workers=_WORKERS, thread_name_prefix='asset-content')
        return _executor


def _after_fork_in_child() -> None:
    # gunicorn --preload: the parent's pool has no threads in the child.
    global _executor
    _executor = None


os.register_at_fork(after_in_child=_after_fork_in_child)


def read_bundle(path: str) -> dict:
    """The ``{asset_type: content}`` file at ``path`` (cached; verified against its hash)."""
    with _lock:
        hit = _cache.get(path)
        if hit is not None:
            _cache.move_to_end(path)
            return hit
    data = backend().get(path)
    if data is None:
        raise WordAssetContentError(f'missing file {path}')
    if hashlib.sha256(data).hexdigest()[:16] != _hash_of(path):
        raise WordAssetContentError(f'hash mismatch for {path}')
    bundle = json.loads(data)
    with _lock:
        _cache[path] = bundle
        while len(_cache) > _CACHE_MAX:
            _cache.popitem(last=False)
    return bundle


def put_bundle(language_id: int, sense_id: int, bundle: dict) -> str:
    """Write ``bundle`` (if not already there) and return its path."""
    from services.exercise_content.store import AlreadyExists
    data = encode(bundle)
    path = path_for(language_id, sense_id, data)
    try:
        backend().put(path, data)
    except AlreadyExists:
        pass  # content-addressed: the same bytes are already stored
    return path


# ---------------------------------------------------------------------------
# Readers
# ---------------------------------------------------------------------------

def hydrate(rows: Iterable[dict], *, strict: bool = False) -> list:
    """Fill ``content`` from Storage for rows whose inline copy is NULL.

    Each distinct file is read once (concurrently). A row whose file cannot be
    read keeps ``content = None`` and is logged; ``strict`` raises instead.
    Returns the rows. The dicts handed out are copies: callers may mutate them.
    """
    rows = list(rows or [])
    wanted = sorted({r['content_path'] for r in rows
                     if r.get('content') is None and r.get('content_path')})
    if not wanted:
        return rows
    bundles: dict = {}
    errors: dict = {}

    def load(p):
        try:
            return p, read_bundle(p), None
        except Exception as exc:  # missing, network, hash
            return p, None, exc

    if len(wanted) == 1:
        results = [load(wanted[0])]
    else:
        results = list(_pool().map(load, wanted))
    for p, bundle, exc in results:
        if exc is not None:
            errors[p] = exc
        else:
            bundles[p] = bundle
    for r in rows:
        if r.get('content') is not None or not r.get('content_path'):
            continue
        bundle = bundles.get(r['content_path'])
        value = None if bundle is None else bundle.get(r.get('asset_type'))
        if value is None:
            err = errors.get(r['content_path']) or WordAssetContentError(
                f"{r['content_path']} has no {r.get('asset_type')!r}")
            if strict:
                raise WordAssetContentError(str(err)) from err
            logger.error('word asset content unavailable (sense %s %s): %s',
                         r.get('sense_id'), r.get('asset_type'), err)
            continue
        r['content'] = json.loads(json.dumps(value))  # a private copy
    return rows


# ---------------------------------------------------------------------------
# Writers
# ---------------------------------------------------------------------------

def sentence_count(asset_type: str, content) -> Optional[int]:
    """What v_ladder_judge_reject_rates counts once content leaves the row."""
    if asset_type != 'prompt1_core' or not isinstance(content, dict):
        return None
    sents = content.get('sentences')
    return len(sents) if isinstance(sents, list) else 0


def row_fields(db, sense_id: int, language_id: int, asset_type: str, content) -> dict:
    """The content fields to put on the ``(sense_id, asset_type)`` row.

    ``write`` mode stores the sense's file first (all its asset types, this one
    replaced) and repoints the sense's other rows at it, so a row only ever
    names a complete, existing file. Raises ``WordAssetContentError`` (writing
    nothing) when another asset of the sense cannot be read: rewriting the
    file without it would lose that asset.
    """
    m = mode()
    if m == 'off':
        return {'content': content}
    fields = {'sentence_n': sentence_count(asset_type, content)}
    if m == 'read':
        return {**fields, 'content': content, 'content_path': None}

    rows = (db.table(TABLE).select('asset_type, content, content_path')
            .eq('sense_id', int(sense_id)).execute().data or [])
    hydrate(rows, strict=True)
    bundle = {r['asset_type']: r['content'] for r in rows if r['asset_type'] != asset_type}
    bundle[asset_type] = content
    path = put_bundle(language_id, sense_id, bundle)
    others = sorted(t for t in bundle if t != asset_type)
    if others:
        (db.table(TABLE).update({'content': None, 'content_path': path})
         .eq('sense_id', int(sense_id)).in_('asset_type', others).execute())
    return {**fields, 'content': None, 'content_path': path}


def reset_state() -> None:
    """Drop the backend and cache (tests)."""
    set_backend(None)
