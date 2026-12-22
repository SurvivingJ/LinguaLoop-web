# routes/auth.py
"""Authentication routes for OTP-based login."""

import logging

from flask import Blueprint, request, jsonify, g, make_response
from utils.validation import validate_email
from middleware.auth import jwt_required, _extract_token
from config import Config

logger = logging.getLogger(__name__)

# Create blueprint
auth_bp = Blueprint('auth', __name__, url_prefix='/api/auth')

# Services are initialized via app context - see _register_blueprints in app.py
# auth_bp.auth_service and auth_bp.device_service are set there


def _client_ip():
    """Best-effort client IP. ProxyFix (app.py) makes request.remote_addr
    reflect the real client when running behind a reverse proxy."""
    return request.remote_addr


def _set_device_cookie(response, raw_token: str):
    """Attach the trusted-device cookie to a Flask response."""
    response.set_cookie(
        Config.DEVICE_COOKIE_NAME,
        raw_token,
        max_age=int(Config.REMEMBER_DEVICE_DURATION.total_seconds()),
        # Mark Secure only when the connection actually is HTTPS. Browsers
        # silently drop Secure cookies on HTTP, which broke local dev when
        # this was gated on Config.DEBUG. request.is_secure honors
        # X-Forwarded-Proto when ProxyFix is installed (see app.py).
        secure=request.is_secure,
        httponly=True,
        samesite='Lax',
        path=Config.DEVICE_COOKIE_PATH,
    )


def _clear_device_cookie(response):
    response.set_cookie(
        Config.DEVICE_COOKIE_NAME,
        '',
        max_age=0,
        secure=request.is_secure,
        httponly=True,
        samesite='Lax',
        path=Config.DEVICE_COOKIE_PATH,
    )


def _set_refresh_cookie(response, raw_token: str, persistent: bool = False):
    """Attach the Supabase refresh token as an HttpOnly cookie.

    Models _set_device_cookie: HttpOnly so JS (and any XSS payload) can't read
    it, Secure when the connection is HTTPS, SameSite=Lax for CSRF resistance,
    and scoped to /api/auth so it's only sent to the rotating auth endpoints.

    persistent=True writes a long-lived cookie (mirrors a "remember this
    device" login); persistent=False writes a session cookie that the browser
    drops on close (mirrors the old sessionStorage behavior). Remembered
    devices that outlive a session are recovered via the trusted-device cookie,
    which re-issues a refresh cookie on device-restore.
    """
    response.set_cookie(
        Config.REFRESH_COOKIE_NAME,
        raw_token,
        max_age=(int(Config.REFRESH_COOKIE_DURATION.total_seconds())
                 if persistent else None),
        secure=request.is_secure,
        httponly=True,
        samesite='Lax',
        path=Config.REFRESH_COOKIE_PATH,
    )


def _clear_refresh_cookie(response):
    response.set_cookie(
        Config.REFRESH_COOKIE_NAME,
        '',
        max_age=0,
        secure=request.is_secure,
        httponly=True,
        samesite='Lax',
        path=Config.REFRESH_COOKIE_PATH,
    )


def _origin_is_allowed() -> bool:
    """Defense-in-depth against CSRF on cookie-bearing endpoints.

    Same-origin POSTs are always allowed. Browsers attach an Origin header to
    same-origin POST/fetch requests, and that origin will NOT generally appear
    in CORS_ORIGINS — that allowlist exists for explicitly-permitted *cross*-
    origin callers. Gating on CORS_ORIGINS alone therefore 403s the app's own
    refresh-token / device-restore calls in production (where the live domain
    isn't in the localhost-default allowlist), silently breaking "remember me".

    We accept the request when Origin is absent, matches the request's own host
    (same-origin — request.host honors X-Forwarded-Host via ProxyFix), or is in
    the configured cross-origin allowlist.
    """
    origin = request.headers.get('Origin')
    if not origin:
        # Same-origin browser POSTs may omit Origin entirely.
        return True
    if origin in Config.CORS_ORIGINS:
        return True
    from urllib.parse import urlsplit
    return urlsplit(origin).netloc == request.host


@auth_bp.route('/send-otp', methods=['POST'])
def send_otp():
    """Send OTP to user's email for authentication."""
    try:
        data = request.get_json(silent=True) or {}
        email = data.get('email', '').strip().lower()
        is_registration = data.get('is_registration', False)

        if not email or not validate_email(email):
            return jsonify({'error': 'Valid email is required'}), 400

        result = auth_bp.auth_service.send_otp(email, is_registration)

        if result['success']:
            return jsonify(result), 200
        else:
            return jsonify(result), 400

    except Exception as e:
        logger.error('Exception in send_otp: %s', e, exc_info=True)
        return jsonify({'error': 'Server error occurred'}), 500


@auth_bp.route('/verify-otp', methods=['POST'])
def verify_otp():
    """
    Verify OTP code and authenticate user.

    Expects JSON with:
        - email: User's email address
        - otp_code: 6-digit OTP code
        - remember_device: bool — if true, issue a long-lived device cookie

    Returns user data and JWT token on success.
    """
    try:
        data = request.get_json() or {}
        email = data.get('email', '').strip().lower()
        token = data.get('otp_code', '').strip()
        remember_device = bool(data.get('remember_device', False))

        if not email or not token:
            return jsonify({
                'success': False,
                'error': 'Email and token are required',
                'message': 'Email and token are required',
                'user': None,
                'jwt_token': None
            }), 400

        # Verify OTP via auth service
        result = auth_bp.auth_service.verify_otp(email, token)

        if result.get('success'):
            user_data = result.get('user', {})

            # Extract refresh token from session if available
            session = result.get('session')
            refresh_token = session.refresh_token if session else None

            response_data = {
                'success': True,
                'message': result.get('message', 'Authentication successful'),
                'user': {
                    'id': user_data.get('id'),
                    'email': user_data.get('email'),
                    'emailVerified': bool(user_data.get('email_verified', True)),
                    'subscriptionTier': user_data.get('subscription_tier', 'free'),
                    'totalTestsTaken': int(user_data.get('total_tests_taken', 0)),
                    'totalTestsGenerated': int(user_data.get('total_tests_generated', 0)),
                    'hasSeenWelcome': bool(user_data.get('has_seen_welcome', False)),
                },
                'jwt_token': result.get('jwt_token'),
                'remembered': False,
            }

            raw_device_token = None
            if remember_device and getattr(auth_bp, 'device_service', None):
                try:
                    raw_device_token, _expires = auth_bp.device_service.issue_device_token(
                        user_id=user_data.get('id'),
                        user_agent=request.headers.get('User-Agent'),
                        ip=_client_ip(),
                    )
                    response_data['remembered'] = True
                except Exception as e:
                    logger.error('Failed to issue device token: %s', e, exc_info=True)
                    # Fall through with remembered=False — login still succeeds.

            response = make_response(jsonify(response_data), 200)
            if raw_device_token:
                _set_device_cookie(response, raw_device_token)
            # Refresh token never travels in the JSON body — it goes into an
            # HttpOnly cookie. Persist it only when the user asked to be
            # remembered; otherwise it's a session cookie that dies on close.
            if refresh_token:
                _set_refresh_cookie(response, refresh_token,
                                    persistent=remember_device)
            return response
        else:
            return jsonify({
                'success': False,
                'message': result.get('error', 'Authentication failed'),
                'user': None,
                'jwt_token': None
            }), 400

    except Exception as e:
        logger.error('Exception in verify_otp: %s', e, exc_info=True)

        return jsonify({
            'success': False,
            'error': 'Server error occurred',
            'message': 'Server error occurred',
            'user': None,
            'jwt_token': None
        }), 500


@auth_bp.route('/refresh-token', methods=['POST'])
def refresh_token():
    """Refresh JWT token using the HttpOnly refresh cookie.

    The refresh token is read from the cookie (not the JSON body) so it's
    never exposed to JavaScript. The rotated token is written back as a cookie
    and the new access token (jwt_token) is returned in the JSON body.
    """
    try:
        # Cookie-bearing endpoint — defend against CSRF.
        if not _origin_is_allowed():
            return jsonify({'error': 'Origin not allowed'}), 403

        refresh_token = request.cookies.get(Config.REFRESH_COOKIE_NAME)

        if not refresh_token:
            return jsonify({'error': 'Refresh token required'}), 400

        result = auth_bp.auth_service.refresh_session(refresh_token)

        if result['success']:
            # Keep the rotated refresh token out of the JSON body; rotate the
            # cookie instead. Session cookie: a refresh on its own doesn't imply
            # a remembered device (that path re-issues via device-restore).
            new_refresh = result.pop('refresh_token', None)
            response = make_response(jsonify(result), 200)
            if new_refresh:
                # Keep the refresh cookie persistent for remembered devices so it
                # survives a browser restart. The device cookie is set only when
                # the user ticked "remember this device" and rides on every
                # /api/auth/* request (path match), so its presence is a reliable
                # "remembered" signal. Without it, fall back to a session cookie
                # that dies on tab close (the unremembered intent).
                persistent = bool(request.cookies.get(Config.DEVICE_COOKIE_NAME))
                _set_refresh_cookie(response, new_refresh, persistent=persistent)
            return response
        else:
            return jsonify(result), 401

    except Exception as e:
        logger.error('Exception in refresh_token: %s', e, exc_info=True)
        return jsonify({'error': 'Server error occurred'}), 500


@auth_bp.route('/device-restore', methods=['POST'])
def device_restore():
    """Silently re-authenticate a remembered device.

    Validates the HttpOnly trusted-device cookie, rotates it, and mints a
    fresh Supabase-shaped JWT. Used by base.html when the short-lived access
    token is missing or expired and there is no usable Supabase refresh
    token in storage.
    """
    if not _origin_is_allowed():
        return jsonify({'error': 'Origin not allowed'}), 403

    device_service = getattr(auth_bp, 'device_service', None)
    if device_service is None:
        return jsonify({'error': 'Device service unavailable'}), 503

    raw_token = request.cookies.get(Config.DEVICE_COOKIE_NAME)
    if not raw_token:
        return jsonify({'error': 'No device token'}), 401

    try:
        restored = device_service.restore_from_token(
            raw_token=raw_token,
            user_agent=request.headers.get('User-Agent'),
            ip=_client_ip(),
        )
    except Exception as e:
        logger.error('device-restore: restore_from_token crashed: %s', e, exc_info=True)
        return jsonify({'error': 'Server error'}), 500

    if not restored:
        # Bad / expired / revoked / reuse — clear the cookie so the browser
        # stops sending it and the user is bounced to /login cleanly.
        response = make_response(jsonify({'error': 'Invalid device token'}), 401)
        _clear_device_cookie(response)
        return response

    # Mint a fresh Supabase-shaped access token for this user.
    minted = auth_bp.auth_service.mint_session_for_user(
        user_id=restored['user_id'],
        email=restored['user_email'],
    )
    if not minted.get('success'):
        return jsonify({'error': 'Failed to mint session'}), 500

    # Fetch the user profile so the frontend can repopulate user_data.
    profile = auth_bp.auth_service.get_user_profile(restored['user_id'])
    user = profile.get('user', {}) if profile.get('success') else {}

    body = {
        'success': True,
        'jwt_token': minted['jwt_token'],
        'user': {
            'id': user.get('id') or restored['user_id'],
            'email': user.get('email') or restored['user_email'],
            'emailVerified': bool(user.get('email_verified', True)),
            'subscriptionTier': user.get('subscription_tier', 'free'),
            'totalTestsTaken': int(user.get('total_tests_taken', 0)),
            'totalTestsGenerated': int(user.get('total_tests_generated', 0)),
            'hasSeenWelcome': bool(user.get('has_seen_welcome', False)),
        },
    }

    response = make_response(jsonify(body), 200)
    _set_device_cookie(response, restored['new_raw_token'])
    # Re-issue the refresh cookie for this remembered device so authFetch can
    # silently refresh the access token without another device-restore.
    if minted.get('refresh_token'):
        _set_refresh_cookie(response, minted['refresh_token'], persistent=True)
    return response


@auth_bp.route('/profile', methods=['GET'])
@jwt_required
def get_profile():
    """Confirm the token belongs to an existing user (login page session check).

    Returns the id only: the one caller reads the status code.
    """
    try:
        result = auth_bp.auth_service.get_user_profile(g.current_user_id)

        if result['success']:
            return jsonify({'success': True, 'user': {'id': result['user'].get('id')}}), 200
        else:
            return jsonify(result), 404

    except Exception as e:
        logger.error('Exception in get_profile: %s', e, exc_info=True)
        return jsonify({'error': 'Server error occurred'}), 500


@auth_bp.route('/mark-welcome-seen', methods=['POST'])
@jwt_required
def mark_welcome_seen():
    """Flag the authenticated user as having seen the welcome page.

    Called by the onboarding "Get Started" button so the welcome page is
    shown exactly once per user. Idempotent.
    """
    try:
        result = auth_bp.auth_service.mark_welcome_seen(g.current_user_id)
        return jsonify(result), 200 if result.get('success') else 500
    except Exception:
        logger.exception('mark-welcome-seen failed')
        return jsonify({'success': False, 'error': 'Server error occurred'}), 500


@auth_bp.route('/logout', methods=['POST'])
@jwt_required
def logout():
    """Logout user - requires JWT authentication."""
    try:
        # Revoke the trusted-device row for this browser (if any) before
        # clearing the cookie. Best-effort: a failure here shouldn't block
        # the user from logging out.
        device_service = getattr(auth_bp, 'device_service', None)
        raw_device_token = request.cookies.get(Config.DEVICE_COOKIE_NAME)
        if device_service and raw_device_token:
            try:
                device_service.revoke_by_raw_token(raw_device_token, reason='logout')
            except Exception:
                logger.exception('Failed to revoke device on logout')

        # The batch-service credential is not a Supabase session.
        is_session = g.supabase_claims.get('role') != 'service_role'
        result = auth_bp.auth_service.logout(
            g.current_user_id,
            access_token=_extract_token(request) if is_session else None,
        )
        status = 200 if result['success'] else 400
        response = make_response(jsonify(result), status)
        _clear_device_cookie(response)
        _clear_refresh_cookie(response)
        return response

    except Exception as e:
        logger.error('Exception in logout: %s', e, exc_info=True)
        return jsonify({'error': 'Server error occurred'}), 500
