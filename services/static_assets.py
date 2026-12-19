"""Static-asset delivery: compression, content-hash URLs, long-lived caching.

Measured 2026-11-11 ([[evaluations/latency-2026-11-11]]): every page re-checked
every static file (Flask's default ``Cache-Control: no-cache``) and sent it
uncompressed — 82 KB of CSS, 60-130 KB of i18n JSON and up to 470 KB of JS on
the session page.

* ``url_for('static', filename=...)`` gains ``?v=<content hash>``. A versioned
  URL is served with a one-year ``Cache-Control``; when the file changes, its
  hash and so its URL change, and browsers fetch the new copy.
* A request WITHOUT ``v`` (ES-module imports resolved relative to a module,
  hand-written ``/static/...`` paths) keeps Flask's default revalidation, so
  nothing can ever be served stale.
* ES modules import each other by relative path, which no template can
  version. ``module_assets('js/session', 'controller.js')`` gives a page an
  import map from each module's plain URL to its ``?v=`` URL (so the whole
  graph is cached for a year and never revalidated) plus the URLs to
  ``modulepreload``.
* Flask-Compress gzips/brotlis HTML, CSS, JS and JSON responses.
* Our own JS and CSS (static/js, static/css; vendor/ is already minified) are
  served minified (rjsmin / rcssmin): 16-21% less after gzip per page,
  measured 2026-12-12. The minified bytes are built once per deploy in the
  gunicorn master before it forks (web/preload.py), so workers share them,
  and lazily per file otherwise. Same URL and ?v= (the hash is of the source).
  ``STATIC_MINIFY=0`` serves the files as they are.
* Static text files (our minified JS/CSS, vendor JS/CSS, JSON, SVG) are
  compressed once per file and version and the bytes kept, instead of
  Flask-Compress compressing them again on every response (2-3 ms per file,
  about 50 ms for the 1.4 MB idiom JSON; efficiency review 2026-12-19). At
  most ``STATIC_COMPRESSED_CACHE_MB`` (default 16) of compressed bytes are
  kept; past that a file is compressed per response as before.
* After the gunicorn master calls :func:`freeze`, the files are treated as
  immutable for the life of the deploy: versions are not re-checked on disk and
  each page's import map is built once.
"""

from __future__ import annotations

import gzip
import hashlib
import logging
import mimetypes
import os
import re
import threading
from typing import Dict, List, Optional, Set, Tuple

from flask import Flask, has_request_context, request, url_for

logger = logging.getLogger(__name__)

ONE_YEAR = 365 * 24 * 3600

# filename -> (mtime_ns, size, short hash)
_hashes: Dict[str, Tuple[int, int, str]] = {}

I18N_LANGS = ('en', 'es', 'ja', 'zh')


FROZEN_CONFIG = 'STATIC_ASSETS_FROZEN'


def freeze(app: Flask) -> None:
    """Treat static/ as immutable from now on (gunicorn master, before the fork).

    A deploy never edits files in place, so versions need no stat per url_for
    and import maps need no rebuild per render. Development servers and tests
    do not call this and keep checking the disk.
    """
    app.config[FROZEN_CONFIG] = True


def _frozen(app: Flask) -> bool:
    return bool(app.config.get(FROZEN_CONFIG))


def file_version(app: Flask, filename: str) -> Optional[str]:
    """Short content hash of a file under static/, or None if it is missing."""
    if _frozen(app):
        hit = _hashes.get(filename)
        if hit:
            return hit[2]
    root = app.static_folder or ''
    path = os.path.normpath(os.path.join(root, filename))
    if not path.startswith(os.path.normpath(root) + os.sep):
        return None
    try:
        st = os.stat(path)
    except OSError:
        return None
    hit = _hashes.get(filename)
    if hit and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
        return hit[2]
    with open(path, 'rb') as fh:
        digest = hashlib.sha1(fh.read()).hexdigest()[:10]
    _hashes[filename] = (st.st_mtime_ns, st.st_size, digest)
    return digest


_STATIC_IMPORT_RE = re.compile(
    r"""^\s*(?:import|export)\s[^'";]*?\sfrom\s*['"](\.{1,2}/[^'"]+)['"]"""
    r"""|^\s*import\s*['"](\.{1,2}/[^'"]+)['"]""",
    re.MULTILINE,
)


def module_files(app: Flask, directory: str) -> List[str]:
    """Every .js file under static/<directory>, as sorted static filenames."""
    root = os.path.normpath(app.static_folder or '')
    top = os.path.normpath(os.path.join(root, directory))
    if not top.startswith(root + os.sep):
        return []
    found = []
    for folder, _dirs, names in os.walk(top):
        for name in names:
            if name.endswith('.js'):
                rel = os.path.relpath(os.path.join(folder, name), root)
                found.append(rel.replace(os.sep, '/'))
    return sorted(found)


def static_import_closure(app: Flask, entry: str) -> List[str]:
    """`entry` plus every module it reaches through static relative imports.

    Dynamic ``import()`` calls are not followed: those modules load on demand.
    """
    root = app.static_folder or ''
    seen: Set[str] = set()
    order: List[str] = []
    todo = [entry]
    while todo:
        filename = todo.pop(0)
        if filename in seen:
            continue
        seen.add(filename)
        try:
            with open(os.path.join(root, filename), encoding='utf-8') as fh:
                source = fh.read()
        except OSError:
            continue
        order.append(filename)
        base = os.path.dirname(filename)
        for match in _STATIC_IMPORT_RE.finditer(source):
            spec = match.group(1) or match.group(2)
            todo.append(os.path.normpath(os.path.join(base, spec)).replace(os.sep, '/'))
    return order


MINIFY_PREFIXES = ('js/', 'css/')

# filename -> (source version, minified bytes)
_minified: Dict[str, Tuple[str, bytes]] = {}
_minified_lock = threading.Lock()


def minify_enabled() -> bool:
    return os.environ.get('STATIC_MINIFY', '1').strip().lower() not in ('0', 'off', 'false', 'no')


def _minifiable(filename: str) -> bool:
    name = filename.replace('\\', '/')
    return (name.startswith(MINIFY_PREFIXES) and name.endswith(('.js', '.css'))
            and '.min.' not in name)


def minify_source(filename: str, text: str) -> str:
    if filename.endswith('.css'):
        import rcssmin
        return rcssmin.cssmin(text)
    import rjsmin
    return rjsmin.jsmin(text)


def minified(app: Flask, filename: str) -> Optional[bytes]:
    """Minified bytes of static/<filename>, or None to serve the file as is."""
    if not minify_enabled() or not _minifiable(filename):
        return None
    version = file_version(app, filename)
    if not version:
        return None
    hit = _minified.get(filename)
    if hit and hit[0] == version:
        return hit[1]
    path = os.path.join(app.static_folder or '', filename)
    try:
        with open(path, 'rb') as fh:
            body = minify_source(filename, fh.read().decode('utf-8')).encode('utf-8')
    except Exception:  # a minifier failure must never break a page
        logger.exception('static minify failed for %s; serving it unminified', filename)
        return None
    with _minified_lock:
        _minified[filename] = (version, body)
    return body


def warm_minified(app: Flask) -> int:
    """Minify every eligible file now (gunicorn master, before the fork)."""
    if not minify_enabled() or not app.static_folder:
        return 0
    count = 0
    for prefix in MINIFY_PREFIXES:
        top = os.path.join(app.static_folder, prefix)
        for dirpath, _dirs, files in os.walk(top):
            for name in files:
                rel = os.path.relpath(os.path.join(dirpath, name), app.static_folder).replace(os.sep, '/')
                if _minifiable(rel) and minified(app, rel) is not None:
                    count += 1
    return count


COMPRESSIBLE_MIMETYPES = frozenset({
    'text/css', 'text/javascript', 'application/javascript', 'application/json',
    'image/svg+xml', 'text/plain',
})
COMPRESS_MIN_BYTES = 1024
COMPRESS_MAX_FILE_BYTES = 4 * 1024 * 1024

try:  # pragma: no cover - brotli is installed with flask-compress
    import brotli as _brotli
except ImportError:  # pragma: no cover
    _brotli = None

# filename -> (source version, etag of the served body, {encoding: bytes})
_compressed: Dict[str, Tuple[str, str, Dict[str, bytes]]] = {}
_compressed_bytes = 0
_compressed_lock = threading.Lock()


def _compressed_budget() -> int:
    try:
        return int(float(os.environ.get('STATIC_COMPRESSED_CACHE_MB', '16')) * 1024 * 1024)
    except ValueError:
        return 16 * 1024 * 1024


def pick_encoding(accept_encoding: str) -> Optional[str]:
    """'br' or 'gzip' as the client accepts them (q > 0), br first; None for neither."""
    prefs: Dict[str, float] = {}
    for part in (accept_encoding or '').split(','):
        token, _, params = part.strip().partition(';')
        token = token.strip().lower()
        if not token:
            continue
        q = 1.0
        for param in params.split(';'):
            key, _, value = param.strip().partition('=')
            if key.strip() == 'q':
                try:
                    q = float(value)
                except ValueError:
                    q = 0.0
        prefs[token] = q
    for encoding in ('br', 'gzip'):
        if encoding == 'br' and _brotli is None:
            continue
        q = prefs.get(encoding, prefs.get('*', 0.0))
        if q > 0:
            return encoding
    return None


def _encode(body: bytes, encoding: str) -> bytes:
    if encoding == 'br':
        return _brotli.compress(body, quality=9)
    return gzip.compress(body, compresslevel=9, mtime=0)


def compressed(app: Flask, filename: str, body: Optional[bytes], encoding: str) -> Optional[Tuple[bytes, str]]:
    """``(encoded bytes, etag of the uncompressed body)`` for a static text
    file, compressed once per version; None to leave the file to the plain view.

    ``body`` is the minified bytes when there are any, else the file is read.
    """
    global _compressed_bytes
    version = file_version(app, filename)
    if not version:
        return None
    hit = _compressed.get(filename)
    if hit and hit[0] == version and encoding in hit[2]:
        return hit[2][encoding], hit[1]
    if body is None:
        if (mimetypes.guess_type(filename)[0] or '') not in COMPRESSIBLE_MIMETYPES:
            return None
        path = os.path.join(app.static_folder or '', filename)
        try:
            size = os.path.getsize(path)
            if not (COMPRESS_MIN_BYTES <= size <= COMPRESS_MAX_FILE_BYTES):
                return None
            with open(path, 'rb') as fh:
                body = fh.read()
        except OSError:
            return None
    elif len(body) < COMPRESS_MIN_BYTES:
        return None
    etag = hit[1] if (hit and hit[0] == version) else hashlib.sha1(body).hexdigest()[:16]
    encoded = _encode(body, encoding)
    with _compressed_lock:
        entry = _compressed.get(filename)
        if not entry or entry[0] != version:
            if entry:
                _compressed_bytes -= sum(len(b) for b in entry[2].values())
            entry = (version, etag, {})
            _compressed[filename] = entry
        if encoding not in entry[2] and _compressed_bytes + len(encoded) <= _compressed_budget():
            entry[2][encoding] = encoded
            _compressed_bytes += len(encoded)
    return encoded, etag


def warm_compressed(app: Flask) -> int:
    """Compress every minified file now, in both encodings (gunicorn master)."""
    count = 0
    for filename, (_version, body) in list(_minified.items()):
        for encoding in ('br', 'gzip'):
            if encoding == 'br' and _brotli is None:
                continue
            if compressed(app, filename, body, encoding) is not None:
                count += 1
    return count


# filename -> etag of the minified body (computed once per version, not per request)
_minified_etags: Dict[str, Tuple[str, str]] = {}


def _cache_headers(app: Flask, resp, filename: str) -> None:
    max_age = app.get_send_file_max_age(filename)
    if max_age:
        resp.cache_control.public = True
        resp.cache_control.max_age = max_age
    else:
        resp.cache_control.no_cache = True


def _install_minifying_static_view(app: Flask) -> None:
    original = app.view_functions.get('static')
    if original is None:
        return

    def static(filename):
        body = minified(app, filename)
        encoding = pick_encoding(request.headers.get('Accept-Encoding', ''))
        hit = compressed(app, filename, body, encoding) if encoding else None
        if hit is None and body is None:
            return original(filename=filename)
        mimetype = mimetypes.guess_type(filename)[0] or 'application/octet-stream'
        if hit is not None:
            data, etag = hit
            resp = app.response_class(data, mimetype=mimetype)
            # Flask-Compress leaves a response that already has an encoding alone.
            resp.headers['Content-Encoding'] = encoding
            resp.vary.add('Accept-Encoding')
            resp.set_etag(f'{etag}:{encoding}')
        else:
            resp = app.response_class(body, mimetype=mimetype)
            version = file_version(app, filename) or ''
            known = _minified_etags.get(filename)
            if not known or known[0] != version:
                known = (version, hashlib.sha1(body).hexdigest()[:16])
                _minified_etags[filename] = known
            resp.set_etag(known[1])
        _cache_headers(app, resp, filename)
        return resp.make_conditional(request)

    app.view_functions['static'] = static


def module_assets(app: Flask, directory: str, entry: Optional[str] = None) -> Dict[str, object]:
    """Import map and preload list for the ES modules under static/<directory>.

    Returns ``{'import_map': {'imports': {plain_url: versioned_url}},
    'preload': [versioned_url, ...], 'entry': versioned_url or None}``.
    ``preload`` is the entry module and everything it imports statically.
    Needs a request or application context (``url_for``). Built once per
    deploy after :func:`freeze` (27 template calls walked and re-read the
    module folders on every render).
    """
    if _frozen(app):
        key = (directory, entry, request.script_root if has_request_context() else '')
        hit = _module_assets_cache.get(key)
        if hit is None:
            hit = _build_module_assets(app, directory, entry)
            _module_assets_cache[key] = hit
        return hit
    return _build_module_assets(app, directory, entry)


_module_assets_cache: Dict[Tuple[str, Optional[str], str], Dict[str, object]] = {}


def _build_module_assets(app: Flask, directory: str, entry: Optional[str]) -> Dict[str, object]:
    imports: Dict[str, str] = {}
    for filename in module_files(app, directory):
        versioned = url_for('static', filename=filename)
        imports[versioned.split('?', 1)[0]] = versioned
    preload: List[str] = []
    entry_url = None
    if entry:
        entry_file = f'{directory}/{entry}'
        entry_url = url_for('static', filename=entry_file)
        preload = [
            url_for('static', filename=f) for f in static_import_closure(app, entry_file)
        ]
    return {'import_map': {'imports': imports}, 'preload': preload, 'entry': entry_url}


def init_static_assets(app: Flask) -> None:
    @app.url_defaults
    def _version_static_urls(endpoint, values):
        if endpoint == 'static' and 'filename' in values and 'v' not in values:
            v = file_version(app, values['filename'])
            if v:
                values['v'] = v

    default_max_age = app.get_send_file_max_age

    def _max_age(filename):
        # static/vendor/<lib>-<version>/... is versioned by its directory and
        # never edited in place (static/vendor/README.md), so it is immutable
        # even when requested without ?v= -- e.g. the webfonts a vendored CSS
        # file references with relative url()s.
        if request.args.get('v') or (filename or '').replace('\\', '/').startswith('vendor/'):
            return ONE_YEAR
        return default_max_age(filename)

    app.get_send_file_max_age = _max_age
    _install_minifying_static_view(app)

    @app.context_processor
    def _asset_versions():
        # i18n JSON is fetched by JS, not via url_for: hand it the versions.
        return {
            'i18n_versions': {
                lang: file_version(app, f'i18n/{lang}.json') for lang in I18N_LANGS
            },
            # Called by the templates that load an ES-module graph.
            'module_assets': lambda directory, entry=None: module_assets(app, directory, entry),
        }

    try:
        from flask_compress import Compress
    except ImportError:  # pragma: no cover - dependency missing in some envs
        logger.warning('flask-compress not installed; responses are not compressed')
        return
    app.config.setdefault('COMPRESS_MIMETYPES', [
        'text/html', 'text/css', 'text/plain', 'text/javascript',
        'application/javascript', 'application/json', 'image/svg+xml',
    ])
    app.config.setdefault('COMPRESS_MIN_SIZE', 1024)
    # Brotli quality 4 / gzip 6: most of the size win for little CPU on a
    # small (hobby-tier) instance.
    app.config.setdefault('COMPRESS_BR_LEVEL', 4)
    app.config.setdefault('COMPRESS_LEVEL', 6)
    Compress(app)
