# middleware/auth.py
"""
Consolidated authentication middleware.

Three decorators (`jwt_required`, `admin_required`, `tier_required`) share a
single `_authenticate` helper.

The HTTP bearer-token bypass uses a dedicated `BATCH_SERVICE_TOKEN` (ADR-014,
2026-05-26), not the Supabase service-role key. It is honoured only by
`jwt_required` — `admin_required` and `tier_required` no longer short-circuit
on `service_role` claims, so a leak of the batch token does not unlock admin
endpoints. If `BATCH_SERVICE_TOKEN` is unset the bypass branch is inert.
"""

from functools import wraps
from flask import request, jsonify, g
from gotrue.errors import AuthApiError, AuthRetryableError
import base64
import hashlib
import hmac
import json
import os
import logging
import threading
import time

logger = logging.getLogger(__name__)


# ============================================================================
# Token validation cache (TASK-774)
# ============================================================================
# `auth.get_user(token)` is a NETWORK CALL to GoTrue, and it ran on every single
# authenticated request. Measured 2026-09-13: the round trip to this project's
# region is 53-108 ms even with keep-alive, so every endpoint in the app paid a
# fixed ~65-150 ms toll before its handler started. On the calibration hot path
# that was a fifth of the time between clicking an answer and seeing whether it
# was right.
#
# Two properties keep this honest:
#
#   * ONLY SUCCESSES ARE CACHED. A rejected token is re-checked every time, so a
#     bad or revoked-then-retried token never gets a free pass from here.
#
#   * AN ENTRY NEVER OUTLIVES ITS TOKEN. The expiry is
#     min(now + TTL, the JWT's own `exp`), read from the payload without
#     verifying it — safe because the value is only ever used to SHORTEN a
#     lifetime, so a forged `exp` can make a cache entry die early and nothing
#     else. A token that has actually expired is therefore never served from
#     cache; GoTrue is asked again and rejects it.
#
# The residual risk is the intended one: a session revoked server-side keeps
# working for at most AUTH_CACHE_TTL_SECONDS. Set it to 0 to disable the cache
# entirely and restore the previous behaviour.
_AUTH_CACHE_TTL = float(os.getenv('AUTH_CACHE_TTL_SECONDS', '60'))
_AUTH_CACHE_MAX = 512
_auth_cache: dict = {}
_auth_cache_lock = threading.Lock()


def _token_exp(token):
    """The JWT's own `exp`, or None. Unverified — see the note above."""
    try:
        payload = token.split('.')[1]
        payload += '=' * (-len(payload) % 4)
        exp = json.loads(base64.urlsafe_b64decode(payload)).get('exp')
        return float(exp) if exp is not None else None
    except Exception:
        return None


def _auth_cache_get(key):
    with _auth_cache_lock:
        entry = _auth_cache.get(key)
        if not entry:
            return None
        expires_at, claims = entry
        if expires_at <= time.time():
            _auth_cache.pop(key, None)
            return None
        return claims


def _auth_cache_put(key, claims, token):
    if _AUTH_CACHE_TTL <= 0:
        return
    expires_at = time.time() + _AUTH_CACHE_TTL
    token_exp = _token_exp(token)
    if token_exp is not None:
        expires_at = min(expires_at, token_exp)
    if expires_at <= time.time():
        return
    with _auth_cache_lock:
        if len(_auth_cache) >= _AUTH_CACHE_MAX:
            # Crude but adequate: drop everything already dead, and if that
            # frees nothing, drop the whole map. This is a latency cache, not a
            # store — losing it costs one round trip per active user.
            now = time.time()
            for k in [k for k, (exp, _) in _auth_cache.items() if exp <= now]:
                _auth_cache.pop(k, None)
            if len(_auth_cache) >= _AUTH_CACHE_MAX:
                _auth_cache.clear()
        _auth_cache[key] = (expires_at, claims)


def _auth_cache_key(token):
    """Hash, so a raw bearer token is never a key in a long-lived dict."""
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def clear_auth_cache():
    """Drop every cached validation. For tests, and for an operator who has just
    revoked a session and does not want to wait out the TTL."""
    with _auth_cache_lock:
        _auth_cache.clear()
        _revoked_tokens.clear()
        _rejections.clear()


# Tokens signed out through this process. A JWT stays cryptographically valid
# until its `exp`, so the local-verification path below would keep accepting a
# logged-out token; this denylist closes that gap for the worker that handled
# the logout. It is per-process: other workers rely on GoTrue (network path) or
# on the token's own expiry (local path).
_REVOKED_MAX = 4096
_REVOKED_FALLBACK_TTL = 3600.0
_revoked_tokens: dict = {}


def revoke_token(token):
    """Forget a token on logout: evict it from the validation cache and refuse
    it in this process until it would have expired anyway."""
    if not token:
        return
    key = _auth_cache_key(token)
    now = time.time()
    until = _token_exp(token) or (now + _REVOKED_FALLBACK_TTL)
    with _auth_cache_lock:
        _auth_cache.pop(key, None)
        if until <= now:
            return
        if len(_revoked_tokens) >= _REVOKED_MAX:
            for k in [k for k, exp in _revoked_tokens.items() if exp <= now]:
                _revoked_tokens.pop(k, None)
            if len(_revoked_tokens) >= _REVOKED_MAX:
                _revoked_tokens.pop(min(_revoked_tokens, key=_revoked_tokens.get))
        _revoked_tokens[key] = until


def _is_revoked(key):
    with _auth_cache_lock:
        until = _revoked_tokens.get(key)
        if until is None:
            return False
        if until <= time.time():
            _revoked_tokens.pop(key, None)
            return False
        return True


# ============================================================================
# Bound on rejected tokens that cost a GoTrue call
# ============================================================================
# Tokens we cannot check locally are sent to GoTrue. Anyone can invent those, so
# each address gets a budget of rejections; past it, no call is made until the
# window ends. Valid tokens never count.
_REJECT_WINDOW_SECONDS = 60.0
_REJECT_LIMIT = 30
_REJECT_MAX_ADDRESSES = 10_000
_rejections: dict = {}


def _over_reject_budget(ip):
    with _auth_cache_lock:
        started, count = _rejections.get(ip, (0.0, 0))
        return count >= _REJECT_LIMIT and time.time() - started < _REJECT_WINDOW_SECONDS


def _count_rejection(ip):
    now = time.time()
    with _auth_cache_lock:
        started, count = _rejections.get(ip, (now, 0))
        if now - started >= _REJECT_WINDOW_SECONDS:
            started, count = now, 0
        if ip not in _rejections and len(_rejections) >= _REJECT_MAX_ADDRESSES:
            _rejections.pop(next(iter(_rejections)))
        _rejections[ip] = (started, count + 1)


def _token_alg(token):
    """The JWT header's `alg`, or None. Unverified; used only for routing."""
    try:
        header = token.split('.')[0]
        header += '=' * (-len(header) % 4)
        return json.loads(base64.urlsafe_b64decode(header)).get('alg')
    except Exception:
        return None


def _verify_locally(token, secret):
    """Verify an HS256 Supabase access token without a network call.

    Returns claims, or None when the token is invalid or expired.
    """
    import jwt
    try:
        payload = jwt.decode(
            token, secret, algorithms=['HS256'], audience='authenticated',
            options={'require': ['exp', 'sub']},
        )
    except jwt.PyJWTError as e:
        logger.warning('Local JWT verification failed: %s', type(e).__name__)
        return None
    if not payload.get('sub') or payload.get('role') != 'authenticated':
        return None
    return {
        'sub': payload['sub'],
        'email': payload.get('email'),
        'role': 'authenticated',
        'aud': 'authenticated',
        'user': None,
    }


# ============================================================================
# Asymmetric (ES256 / RS256) tokens: verified against the project JWKS (TASK-1239)
# ============================================================================
# Supabase signs user access tokens with the project's asymmetric key (ES256).
# The public keys are published at <SUPABASE_URL>/auth/v1/.well-known/jwks.json;
# PyJWKClient keeps the set for JWKS_CACHE_SECONDS (default 3600). A token naming a
# key id it has not seen triggers a refetch (key rotation), at most one per 30 s; a
# key id still missing is refused here, so inventing ids costs no GoTrue call. Checked:
# signature, exp, aud=authenticated, iss=<SUPABASE_URL>/auth/v1, role.
#
# Trade-off (owner's decision, 2026-12-11): a session signed out server-side
# keeps verifying until its token expires (Supabase default: one hour). Tokens
# revoked through this app's own logout are still refused (_revoked_tokens).
#
# When the key set cannot be fetched, the token goes to GoTrue (the same call that
# verifies every other kind of token), so an outage of the JWKS endpoint never
# locks anyone out. There is no switch: local verification is how these tokens
# are checked.
_ASYMMETRIC_ALGS = ('ES256', 'RS256')
_jwks_client = None
_jwks_lock = threading.Lock()


class JwksUnavailable(Exception):
    """The key set could not be fetched; the caller falls back to GoTrue."""


def _supabase_auth_base():
    url = (os.getenv('SUPABASE_URL') or '').rstrip('/')
    return f'{url}/auth/v1' if url else None


def _get_jwks_client():
    global _jwks_client
    with _jwks_lock:
        if _jwks_client is None:
            import jwt
            base = _supabase_auth_base()
            if not base:
                return None
            _jwks_client = jwt.PyJWKClient(
                f'{base}/.well-known/jwks.json',
                cache_jwk_set=True,
                lifespan=int(os.getenv('JWKS_CACHE_SECONDS', '3600')),
                timeout=5,
            )
        return _jwks_client


def reset_jwks_client():
    """Forget the cached key set (tests)."""
    global _jwks_client
    with _jwks_lock:
        _jwks_client = None


def _verify_with_jwks(token):
    """Verify an ES256/RS256 Supabase access token against the project JWKS.

    Returns claims, or None when the token is invalid or expired. Raises
    ``JwksUnavailable`` when the key set cannot be fetched (the caller then asks
    GoTrue).
    """
    import jwt
    client = _get_jwks_client()
    if client is None:
        raise JwksUnavailable('SUPABASE_URL not set')
    try:
        signing_key = client.get_signing_key_from_jwt(token)
    except jwt.PyJWKClientConnectionError as e:
        raise JwksUnavailable(str(e)) from e
    except jwt.PyJWTError as e:  # malformed header, or no key with that id
        logger.warning('Local JWT verification failed: %s', type(e).__name__)
        return None
    try:
        payload = jwt.decode(
            token, signing_key.key, algorithms=list(_ASYMMETRIC_ALGS),
            audience='authenticated', issuer=_supabase_auth_base(),
            options={'require': ['exp', 'sub', 'iss']},
        )
    except jwt.PyJWTError as e:
        logger.warning('Local JWT verification failed: %s', type(e).__name__)
        return None
    if not payload.get('sub') or payload.get('role') != 'authenticated':
        return None
    return {
        'sub': payload['sub'],
        'email': payload.get('email'),
        'role': 'authenticated',
        'aud': 'authenticated',
        'user': None,
    }


def _extract_token(req):
    """Extract JWT token from Authorization header."""
    auth_header = req.headers.get('Authorization')
    if auth_header and auth_header.startswith('Bearer '):
        return auth_header.split(' ')[1]
    return None


def _get_supabase_client():
    """Get Supabase client from factory (lazy import to avoid circular deps)."""
    from services.supabase_factory import get_supabase
    return get_supabase()


def _get_supabase_admin():
    """Get admin Supabase client from factory (lazy import to avoid circular deps)."""
    from services.supabase_factory import get_supabase_admin
    return get_supabase_admin()


# ============================================================================
# Shared authentication helper — single source of truth for HI-01 / HI-02
# ============================================================================

def _authenticate(token):
    """Resolve a bearer token to Supabase claims, once per request.

    The rate limiter and the route's decorator both ask. Successes come from the
    validation cache the second time; a rejection is remembered on the request.
    """
    rejected = g.get('_rejected_token')
    if rejected and rejected[0] == token:
        return None, rejected[1]
    claims, err = _check_token(token)
    if err:
        g._rejected_token = (token, err)
    return claims, err


def _check_token(token):
    """Resolve a bearer token to Supabase claims.

    Returns ``(claims, error_response)``:
      - on success: ``(claims_dict, None)``
      - on failure: ``(None, (flask_response, status_code))``
    """
    if not token:
        return None, (jsonify({'error': 'Token missing'}), 401)

    # Batch-service bypass (ADR-014). Decoupled from SUPABASE_SERVICE_ROLE_KEY
    # so a leak of either credential no longer compromises both planes.
    # Honoured only by jwt_required — admin_required / tier_required treat
    # the synthetic service-account identity like any other user (no tier row
    # → 403). Unset = feature off.
    batch_token = os.getenv('BATCH_SERVICE_TOKEN')
    if batch_token and hmac.compare_digest(
        token.encode('utf-8'), batch_token.encode('utf-8'),
    ):
        logger.info('Batch-service bypass used on %s', request.path)
        return {
            'sub': 'service-account',
            'email': 'batch-service@internal',
            'role': 'service_role',
            'user': None,
        }, None

    cache_key = _auth_cache_key(token)
    if _is_revoked(cache_key):
        return None, (jsonify({'error': 'Invalid or expired token'}), 401)
    cached = _auth_cache_get(cache_key)
    if cached is not None:
        return cached, None

    # Local verification: HS256 against the shared secret (when configured),
    # ES256 / RS256 against the project JWKS. Anything else goes to GoTrue.
    alg = _token_alg(token)
    jwt_secret = os.getenv('SUPABASE_JWT_SECRET')
    if jwt_secret and alg == 'HS256':
        claims = _verify_locally(token, jwt_secret)
        if claims is None:
            return None, (jsonify({'error': 'Invalid or expired token'}), 401)
        _auth_cache_put(cache_key, claims, token)
        return claims, None
    if alg in _ASYMMETRIC_ALGS:
        try:
            claims = _verify_with_jwks(token)
        except JwksUnavailable as e:
            logger.warning('JWKS unavailable, asking GoTrue: %s', e)
        else:
            if claims is None:
                return None, (jsonify({'error': 'Invalid or expired token'}), 401)
            _auth_cache_put(cache_key, claims, token)
            return claims, None

    ip = request.remote_addr
    if _over_reject_budget(ip):
        return None, (jsonify({'error': 'Too many requests. Please try again later.'}), 429)
    try:
        user_response = _get_supabase_client().auth.get_user(token)
        if not user_response or not user_response.user:
            _count_rejection(ip)
            return None, (jsonify({'error': 'Invalid or expired token'}), 401)
        user = user_response.user
        claims = {
            'sub': user.id,
            'email': user.email,
            'role': 'authenticated',
            'aud': 'authenticated',
            'user': user,
        }
        # Successes only. A rejection falls through to the handlers below and is
        # never remembered.
        _auth_cache_put(cache_key, claims, token)
        return claims, None
    except AuthApiError as e:
        _count_rejection(ip)
        logger.warning('Auth API error: %s', e.message)
        return None, (jsonify({'error': 'Invalid or expired token'}), 401)
    except AuthRetryableError as e:
        logger.error('Auth service temporarily unavailable: %s', e)
        return None, (jsonify({'error': 'Authentication service unavailable'}), 503)
    except Exception as e:
        logger.error('JWT validation failed: %s', e, exc_info=True)
        return None, (jsonify({'error': 'Invalid token'}), 401)


def _set_user_context(claims):
    """Populate Flask ``g`` with the same fields the legacy decorators set."""
    g.supabase_claims = claims
    g.current_user_id = claims['sub']
    if claims.get('user') is not None:
        g.current_user = claims['user']


def get_optional_user_id(req) -> str | None:
    """Best-effort caller identity for endpoints that must stay reachable
    anonymously (e.g. public test preview/taking) but can personalize when a
    valid token happens to be present. Never raises, never blocks the
    request -- any missing/invalid/expired token just yields None, same as
    no Authorization header at all.
    """
    token = _extract_token(req)
    if not token:
        return None
    claims, err = _authenticate(token)
    if err or not claims:
        return None
    return claims.get('sub')


def _user_has_tier(user_id, allowed):
    """True iff the user's tier_code (via subscription_tier_id) is in ``allowed``."""
    result = _get_supabase_admin().table('users')\
        .select('dim_subscription_tiers(tier_code)').eq('id', user_id).execute()
    if not result.data:
        return False
    tier = result.data[0].get('dim_subscription_tiers') or {}
    return tier.get('tier_code') in allowed


# ============================================================================
# Decorators
# ============================================================================

def jwt_required(f):
    """Endpoint requires a valid JWT (or the service-role key)."""
    @wraps(f)
    def decorated(*args, **kwargs):
        claims, err = _authenticate(_extract_token(request))
        if err:
            return err
        _set_user_context(claims)
        return f(*args, **kwargs)
    return decorated


def admin_required(f):
    """Endpoint requires admin/moderator tier.

    ADR-014: batch-service identity is **not** honoured here. A service-account
    request falls through to the tier check, finds no users row for
    ``sub='service-account'``, and 403s — the desired outcome.
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        claims, err = _authenticate(_extract_token(request))
        if err:
            return err
        _set_user_context(claims)

        if not _user_has_tier(claims['sub'], ('admin', 'moderator')):
            logger.warning('[AUTH] Admin access denied for user_id=%s', claims['sub'])
            return jsonify({'error': 'Admin access required'}), 403

        logger.info('[AUTH] Admin access granted for user_id=%s', claims['sub'])
        return f(*args, **kwargs)
    return decorated


def tier_required(required_tiers):
    """Endpoint requires subscription_tier ∈ ``required_tiers``.

    ADR-014: batch-service identity is **not** honoured here (see admin_required).
    """
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            claims, err = _authenticate(_extract_token(request))
            if err:
                return err
            _set_user_context(claims)

            if not _user_has_tier(claims['sub'], tuple(required_tiers)):
                logger.warning(
                    '[AUTH] Tier access denied for user_id=%s required=%s',
                    claims['sub'], required_tiers,
                )
                return jsonify({
                    'error': f'Requires {" or ".join(required_tiers)} access'
                }), 403

            logger.info('[AUTH] Tier access granted for user_id=%s', claims['sub'])
            return f(*args, **kwargs)
        return decorated
    return decorator
