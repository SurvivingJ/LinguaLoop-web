"""Response security headers."""

import os
import secrets

from flask import abort, g, request

# Content-Security-Policy. Scripts run only from this origin or, for the inline
# import maps (browsers cannot load an import map from a file), with this
# request's nonce: no 'unsafe-inline' for scripts. Styles keep 'unsafe-inline'
# (style attributes are everywhere; a later step). Bootstrap, Font Awesome and
# Bootstrap Icons are self-hosted under static/vendor/; the only third party
# left is Google Fonts.
#
# CSP_MODE: enforce (default) | report (Report-Only, blocks nothing) | off.
CSP_MODES = ('enforce', 'report', 'off')


def csp_policy(nonce: str) -> str:
    return "; ".join([
        "default-src 'self'",
        f"script-src 'self' 'nonce-{nonce}'",
        "script-src-attr 'none'",
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
        "font-src 'self' data: https://fonts.gstatic.com",
        "img-src 'self' data: https:",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "frame-ancestors 'self'",
    ])


def csp_mode() -> str:
    mode = (os.environ.get('CSP_MODE') or 'enforce').strip().lower()
    return mode if mode in CSP_MODES else 'enforce'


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
            mode = csp_mode()
            if mode != 'off':
                header = ('Content-Security-Policy' if mode == 'enforce'
                          else 'Content-Security-Policy-Report-Only')
                response.headers.setdefault(header, csp_policy(csp_nonce()))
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
