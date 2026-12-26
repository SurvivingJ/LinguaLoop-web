"""Response security headers."""

import secrets
from urllib.parse import urlsplit

from flask import abort, g, request

from config import Config

# Content-Security-Policy. Scripts run only from this origin or, for the inline
# import maps (browsers cannot load an import map from a file), with this
# request's nonce: no 'unsafe-inline' for scripts. Styles keep 'unsafe-inline'
# (style attributes are everywhere; a later step). Bootstrap, Font Awesome and
# Bootstrap Icons are self-hosted under static/vendor/; the only third party
# left is Google Fonts. Audio (tests, exercises, shadowing clips) is served from
# R2, so media-src names both the host stored in the database's audio URLs and
# the R2 public host new uploads are given (R2_PUBLIC_URL); the two can differ,
# and the browser refuses every clip from a host that is not named.
#
# The policy is always enforced on HTML responses: there is no switch to report-only or off.


def _origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def csp_policy(nonce: str) -> str:
    audio_hosts = " ".join(dict.fromkeys(
        _origin(url) for url in (Config.STORED_AUDIO_URL, Config.R2_PUBLIC_URL)))
    return "; ".join([
        "default-src 'self'",
        f"script-src 'self' 'nonce-{nonce}'",
        "script-src-attr 'none'",
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
        "font-src 'self' data: https://fonts.gstatic.com",
        "img-src 'self' data: https:",
        f"media-src 'self' {audio_hosts}",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "frame-ancestors 'self'",
    ])


def csp_nonce() -> str:
    """This request's script nonce (templates: ``nonce="{{ csp_nonce() }}"``)."""
    nonce = getattr(g, '_csp_nonce', None)
    if nonce is None:
        nonce = g._csp_nonce = secrets.token_urlsafe(18)
    return nonce


HSTS = 'max-age=31536000'

STATIC_HEADERS = {
    'X-Content-Type-Options': 'nosniff',
    'X-Frame-Options': 'SAMEORIGIN',
    'Referrer-Policy': 'strict-origin-when-cross-origin',
}


def init_security_headers(app):
    @app.after_request
    def _apply_security_headers(response):
        for name, value in STATIC_HEADERS.items():
            response.headers.setdefault(name, value)
        # request.is_secure reflects X-Forwarded-Proto through ProxyFix.
        if request.is_secure:
            response.headers.setdefault('Strict-Transport-Security', HSTS)
        if response.headers.get('Content-Type', '').startswith('text/html'):
            response.headers.setdefault('Content-Security-Policy', csp_policy(csp_nonce()))
        return response

    app.jinja_env.globals['csp_nonce'] = csp_nonce


def init_request_size_limit(app):
    """Refuse an oversized body before any view runs.

    Flask enforces MAX_CONTENT_LENGTH lazily, when the body is first read; a
    view that reads it inside a broad ``except`` would turn the 413 into a 500.
    """

    @app.before_request
    def _reject_oversized_body():
        limit = app.config.get('MAX_CONTENT_LENGTH')
        if limit and request.content_length and request.content_length > limit:
            abort(413)
