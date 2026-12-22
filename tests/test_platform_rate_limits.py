"""Rate limiting: off under the normal test config, enforced when switched on."""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from middleware.auth import clear_auth_cache
from tests.conftest import TestConfig as BaseTestConfig
from tests.conftest import _make_mock_dimension_service, _make_mock_supabase
from web.rate_limits import ENDPOINT_LIMITS, EXEMPT_ENDPOINTS


class RateLimitedConfig(BaseTestConfig):
    RATELIMIT_ENABLED_IN_TESTS = True
    RATELIMIT_STORAGE_URI = 'memory://'
    RATELIMIT_API_DEFAULT = '8 per minute'


def _build(config):
    mock_supabase = _make_mock_supabase()
    # Each bearer token is its own user: "Bearer user-a" -> id "user-a".
    mock_supabase.auth.get_user.side_effect = lambda token: SimpleNamespace(
        user=SimpleNamespace(id=token, email=f'{token}@example.com'))
    with patch('services.supabase_factory.get_supabase', return_value=mock_supabase), \
         patch('services.supabase_factory.get_supabase_admin', return_value=mock_supabase), \
         patch('app.DimensionService') as dim, \
         patch('app.AuthService'):
        data = _make_mock_dimension_service()
        dim.initialize = MagicMock()
        dim.get_all_languages = MagicMock(side_effect=data['get_all_languages'])
        dim.get_all_test_types = MagicMock(side_effect=data['get_all_test_types'])
        dim._test_types_metadata = []
        from app import create_app
        flask_app = create_app(config)
        flask_app.supabase = flask_app.supabase_service = mock_supabase
        yield flask_app


@pytest.fixture()
def limited_app():
    clear_auth_cache()
    yield from _build(RateLimitedConfig)
    clear_auth_cache()


@pytest.fixture()
def limited(limited_app):
    from routes.auth import auth_bp
    auth_bp.auth_service = MagicMock()
    auth_bp.auth_service.send_otp.return_value = {'success': True}
    return limited_app.test_client()


def _send_otp(client, email, ip='203.0.113.1'):
    return client.post('/api/auth/send-otp', json={'email': email},
                       headers={'X-Forwarded-For': ip})


def _bearer(user):
    return {'Authorization': f'Bearer {user}'}


def test_limiter_is_off_under_the_default_test_config(app, client):
    assert app.extensions['rate_limiter'].enabled is False
    for _ in range(30):
        assert client.post('/api/auth/send-otp', json={}).status_code != 429


def test_every_configured_endpoint_exists(limited_app):
    for endpoint in list(ENDPOINT_LIMITS) + list(EXEMPT_ENDPOINTS):
        assert endpoint in limited_app.view_functions, endpoint


def test_send_otp_is_limited_per_ip(limited):
    # A different address each time, so only the per-IP limit can trip.
    codes = [_send_otp(limited, f'user{i}@example.com').status_code for i in range(6)]
    assert codes == [200] * 5 + [429]


def test_rate_limited_response_uses_the_error_envelope(limited):
    for i in range(5):
        _send_otp(limited, f'user{i}@example.com')
    resp = _send_otp(limited, 'last@example.com')
    assert resp.status_code == 429
    assert json.loads(resp.data) == {
        'status': 'error',
        'error': 'Too many requests. Please try again later.',
        'error_code': 'RATE_LIMITED',
    }
    assert int(resp.headers['Retry-After']) > 0


def test_send_otp_is_limited_per_email_across_ips(limited):
    codes = [_send_otp(limited, 'Victim@Example.com ', ip=f'198.51.100.{i}').status_code
             for i in range(4)]
    assert codes == [200] * 3 + [429]
    # Another address from a fresh IP is unaffected.
    assert _send_otp(limited, 'other@example.com', ip='198.51.100.99').status_code == 200


def test_ip_limit_follows_the_forwarded_client_address(limited):
    for i in range(5):
        _send_otp(limited, f'a{i}@example.com', ip='203.0.113.7')
    assert _send_otp(limited, 'a9@example.com', ip='203.0.113.7').status_code == 429
    assert _send_otp(limited, 'b@example.com', ip='203.0.113.8').status_code == 200


def test_verify_otp_is_limited_per_ip(limited):
    from routes.auth import auth_bp
    auth_bp.auth_service.verify_otp.return_value = {'success': False, 'error': 'bad code'}
    codes = [limited.post('/api/auth/verify-otp',
                          json={'email': f'u{i}@example.com', 'otp': '000000'},
                          headers={'X-Forwarded-For': '203.0.113.5'}).status_code
             for i in range(11)]
    assert 429 not in codes[:10]
    assert codes[10] == 429


def test_user_limit_is_keyed_on_the_verified_user_not_the_ip(limited):
    def submit(user, ip):
        return limited.post('/api/word-list/submit', json={},
                            headers={**_bearer(user), 'X-Forwarded-For': ip}).status_code

    # An endpoint with its own limit (5/hour) is not also bound by the API default.
    assert 429 not in [submit('user-a', '192.0.2.1') for _ in range(5)]
    assert submit('user-a', '192.0.2.1') == 429
    # Same user from another IP is still limited; another user on the first IP is not.
    assert submit('user-a', '192.0.2.2') == 429
    assert submit('user-b', '192.0.2.1') != 429


def test_word_list_submit_has_its_own_per_user_limit(limited):
    def submit(user):
        return limited.post('/api/word-list/submit', json={}, headers=_bearer(user)).status_code

    codes = [submit('user-a') for _ in range(6)]
    assert 429 not in codes[:5]
    assert codes[5] == 429
    assert submit('user-b') != 429


def test_unauthenticated_requests_fall_back_to_the_ip(limited):
    codes = [limited.get('/api/metadata', headers={'X-Forwarded-For': '192.0.2.50'}).status_code
             for _ in range(9)]
    assert codes == [200] * 8 + [429]
    assert limited.get('/api/metadata', headers={'X-Forwarded-For': '192.0.2.51'}).status_code == 200


def test_pages_static_and_health_are_not_rate_limited(limited):
    for _ in range(12):
        assert limited.get('/login').status_code == 200
        assert limited.get('/api/health').status_code == 200


def test_rejected_tokens_stop_costing_an_auth_call(limited_app):
    """Tokens only GoTrue can judge: a budget of rejections per address."""
    from gotrue.errors import AuthApiError
    from middleware import auth
    client = limited_app.test_client()
    get_user = MagicMock(side_effect=AuthApiError('bad jwt', 403, 'bad_jwt'))
    supabase = MagicMock()
    supabase.auth.get_user = get_user

    def call(token, ip):
        return client.get('/api/users/preferences',
                          headers={**_bearer(token), 'X-Forwarded-For': ip}).status_code

    with patch('middleware.auth._get_supabase_client', return_value=supabase):
        # One call per request, though the limiter and the route both ask.
        assert call('junk', '203.0.113.50') == 401
        assert get_user.call_count == 1
        with patch.object(auth, '_REJECT_LIMIT', 3):
            codes = [call(f'junk-{i}', '203.0.113.50') for i in range(5)]
            assert codes == [401, 401, 429, 429, 429]
            assert get_user.call_count == 3
            assert call('junk-x', '203.0.113.51') == 401


def test_oversized_text_is_refused_or_cut(client, auth_headers, mock_supabase):
    from routes.practice import MAX_USER_RESPONSE_CHARS
    from routes.reports import MAX_DESCRIPTION_CHARS
    body = {'report_category': 'other', 'description': 'x' * (MAX_DESCRIPTION_CHARS + 1)}
    assert client.post('/api/reports/submit', json=body, headers=auth_headers).status_code == 400

    body.update(description='long enough text', user_agent='u' * 9000, current_page=['not', 'text'])
    client.post('/api/reports/submit', json=body, headers=auth_headers)
    row = next(c.args[0] for c in mock_supabase.table.return_value.insert.call_args_list
               if 'report_category' in c.args[0])
    assert len(row['user_agent']) == 500 and isinstance(row['current_page'], str)

    for bad in ({'typed': 'x' * MAX_USER_RESPONSE_CHARS}, 'text', ['x']):
        resp = client.post('/api/practice/attempt', headers=auth_headers,
                           json={'exercise_id': 'e1', 'is_correct': True, 'user_response': bad})
        assert resp.status_code == 400
