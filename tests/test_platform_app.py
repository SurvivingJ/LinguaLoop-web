"""App wiring: single build, page table, headers, body cap, error envelopes."""

import importlib
import json
import sys
from unittest.mock import MagicMock
from urllib.parse import urlsplit

import pytest
from flask import url_for

from web.pages import LOGIN_REDIRECTS, PAGES
import re

from config import Config
from web.security import csp_policy


def _json(resp):
    return json.loads(resp.data)


# ---------------------------------------------------------------------------
# The app is built exactly once
# ---------------------------------------------------------------------------

def test_importing_app_does_not_build_an_application():
    import app as app_module
    assert not hasattr(app_module, 'app')


def test_wsgi_builds_the_application_once(monkeypatch):
    import app as app_module
    built = MagicMock(name='flask_app')
    factory = MagicMock(return_value=built)
    monkeypatch.setattr(app_module, 'create_app', factory)
    monkeypatch.delitem(sys.modules, 'wsgi', raising=False)

    wsgi = importlib.import_module('wsgi')

    assert factory.call_count == 1
    assert wsgi.app is built
    sys.modules.pop('wsgi', None)


def test_never_read_app_attributes_are_gone(app):
    for name in ('test_service', 'practice_session_service', 'service_factory', 'prompt_service'):
        assert not hasattr(app, name)


# ---------------------------------------------------------------------------
# Page routes
# ---------------------------------------------------------------------------

EXPECTED_PAGE_URLS = {
    'index': '/',
    'login': '/login',
    'signup': '/signup',
    'welcome': '/welcome',
    'language_selection': '/language-selection',
    'tests': '/tests',
    'profile': '/profile',
    'study_plan_page': '/study-plan',
    'study_session_page': '/session',
    'test_preview': '/test/abc/preview',
    'test_prestudy_page': '/test/abc/prestudy',
    'test_page': '/test/abc',
    'pinyin_test_page': '/test/abc/pinyin',
    'pitch_accent_test_page': '/test/abc/pitch-accent',
    'dictation_test_page': '/test/abc/dictation',
    'shadowing_test_page': '/test/abc/shadowing',
    'flashcards': '/flashcards',
    'word_list_page': '/word-list',
    'calibration_page': '/calibration',
    'placement_page': '/placement',
    'level_test_page': '/level-test',
    'classifier_drill_page': '/classifier-drill',
    'counter_drill_page': '/counter-drill',
    'particle_drill_page': '/particle-drill',
    'conjugation_drill_page': '/conjugation-drill',
    'reading_drill_page': '/reading-drill',
    'grammar_drill_zh_page': '/grammar-drill/zh',
    'grammar_drill_ja_page': '/grammar-drill/ja',
    'grammar_drill_page': '/grammar-drill',
    'idiom_trainer_zh_page': '/idiom-trainer/zh',
    'idiom_trainer_ja_page': '/idiom-trainer/ja',
    'idiom_trainer_page': '/idiom-trainer',
    'dual_translation_page': '/dual-translation',
    'dual_translation_profile_page': '/dual-translation/profile',
    'knowledge_page': '/knowledge',
    'root_garden_page': '/root-garden',
    'admin_vocab_preview': '/admin/vocab-preview',
    'logout': '/logout',
}


def test_page_table_covers_every_known_endpoint():
    declared = {endpoint for _, endpoint, _ in PAGES} | {e for _, e in LOGIN_REDIRECTS}
    assert declared == set(EXPECTED_PAGE_URLS)


@pytest.mark.parametrize('endpoint,url', sorted(EXPECTED_PAGE_URLS.items()))
def test_page_endpoint_keeps_its_name_and_url(app, endpoint, url):
    values = {'slug': 'abc'} if '/abc' in url else {}
    with app.test_request_context():
        assert url_for(endpoint, **values) == url


@pytest.mark.parametrize('rule,endpoint,template', PAGES)
def test_page_renders_its_template(app, client, rule, endpoint, template):
    assert (app.jinja_loader.searchpath and
            app.jinja_env.get_template(template) is not None)
    resp = client.get(rule.replace('<slug>', 'abc'))
    assert resp.status_code == 200
    assert resp.content_type.startswith('text/html')


@pytest.mark.parametrize('url', ['/', '/logout'])
def test_login_redirects(client, url):
    resp = client.get(url)
    assert resp.status_code == 302
    assert resp.headers['Location'].endswith('/login')


# ---------------------------------------------------------------------------
# Security headers
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('url', ['/login', '/api/health', '/api/does-not-exist'])
def test_security_headers_on_every_response(client, url):
    resp = client.get(url)
    assert resp.headers['X-Content-Type-Options'] == 'nosniff'
    assert resp.headers['X-Frame-Options'] == 'SAMEORIGIN'
    assert resp.headers['Referrer-Policy'] == 'strict-origin-when-cross-origin'
    assert 'Strict-Transport-Security' not in resp.headers


def test_hsts_only_when_the_request_is_secure(client):
    resp = client.get('/api/health', headers={'X-Forwarded-Proto': 'https'})
    assert resp.headers['Strict-Transport-Security'].startswith('max-age=')


def _nonce(policy):
    return re.search(r"'nonce-([A-Za-z0-9_-]+)'", policy).group(1)


def test_csp_is_enforced_without_unsafe_inline_scripts(client):
    resp = client.get('/login')
    policy = resp.headers['Content-Security-Policy']
    assert 'Content-Security-Policy-Report-Only' not in resp.headers
    script_src = next(d for d in policy.split('; ') if d.startswith('script-src '))
    assert "'unsafe-inline'" not in script_src and "'unsafe-eval'" not in script_src
    assert "script-src-attr 'none'" in policy and "object-src 'none'" in policy
    assert policy == csp_policy(_nonce(policy))


def test_csp_allows_audio_from_the_storage_host(client):
    """Audio URLs are cross-origin (Config.get_audio_url)."""
    policy = client.get('/login').headers['Content-Security-Policy']
    media_src = next(d for d in policy.split('; ') if d.startswith('media-src '))
    audio = urlsplit(Config.get_audio_url('x'))
    assert f'{audio.scheme}://{audio.netloc}' in media_src.split()


def test_csp_allows_stored_audio_when_uploads_use_another_host(client, monkeypatch):
    """Stored URLs keep their host when R2_PUBLIC_URL points elsewhere."""
    monkeypatch.setattr(Config, 'R2_PUBLIC_URL', 'https://pub-example.r2.dev')
    policy = client.get('/login').headers['Content-Security-Policy']
    media_src = next(d for d in policy.split('; ') if d.startswith('media-src '))
    assert media_src == ("media-src 'self' https://audio.linguadojo.com "
                         "https://pub-example.r2.dev")


def test_csp_nonce_is_fresh_per_request(client):
    a = _nonce(client.get('/login').headers['Content-Security-Policy'])
    b = _nonce(client.get('/login').headers['Content-Security-Policy'])
    assert a != b and len(a) >= 22


def test_csp_is_not_sent_on_json(client):
    resp = client.get('/api/health')
    assert 'Content-Security-Policy' not in resp.headers


_INLINE_SCRIPT = re.compile(r'<script\b(?![^>]*\bsrc=)([^>]*)>', re.I)
_HANDLER_ATTR = re.compile(r'<[a-z][^>]*\son[a-z]+\s*=', re.I)


@pytest.mark.parametrize('rule,endpoint,template', PAGES)
def test_every_page_passes_its_own_csp(client, rule, endpoint, template):
    """Every inline script on a rendered page carries this response's nonce
    (JSON data blocks are not executed and need none), and no element has an
    inline event handler (script-src-attr 'none')."""
    url = re.sub(r'<(?:\w+:)?(\w+)>', lambda m: '1' if 'id' in m.group(1) else 'x', rule)
    resp = client.get(url)
    if resp.status_code != 200 or not resp.content_type.startswith('text/html'):
        pytest.skip(f'{url} -> {resp.status_code}')
    html = resp.get_data(as_text=True)
    nonce = _nonce(resp.headers['Content-Security-Policy'])
    for attrs in _INLINE_SCRIPT.findall(html):
        if 'application/json' in attrs:
            continue
        assert f'nonce="{nonce}"' in attrs, f'{url}: inline <script{attrs}> without the nonce'
    assert not _HANDLER_ATTR.search(html), f'{url}: inline event handler'


def test_no_template_has_inline_handlers_or_unnonced_scripts():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / 'templates'
    for path in root.rglob('*.html'):
        text = path.read_text(encoding='utf-8')
        assert not _HANDLER_ATTR.search(text), f'{path.name}: inline event handler'
        for attrs in _INLINE_SCRIPT.findall(text):
            if 'application/json' in attrs:
                continue
            assert 'nonce="{{ csp_nonce() }}"' in attrs, f'{path.name}: inline <script{attrs}>'


# ---------------------------------------------------------------------------
# Request size
# ---------------------------------------------------------------------------

def test_default_body_cap_is_one_megabyte(app):
    assert app.config['MAX_CONTENT_LENGTH'] == 1024 * 1024


def test_oversized_body_is_rejected_with_413(app, client, auth_headers):
    # send-otp reads the body inside a broad except; the cap must still win.
    resp = client.post('/api/auth/send-otp', data='x' * (app.config['MAX_CONTENT_LENGTH'] + 1),
                       content_type='application/json')
    assert resp.status_code == 413
    assert _json(resp) == {
        'status': 'error', 'error': 'Request body too large', 'error_code': 'PAYLOAD_TOO_LARGE',
    }


# ---------------------------------------------------------------------------
# Error handling
# ---------------------------------------------------------------------------

@pytest.fixture()
def failing_app(app):
    def boom():
        raise RuntimeError('secret detail')
    app.add_url_rule('/api/_boom', 'api_boom', boom)
    app.add_url_rule('/_boom', 'page_boom', boom)
    return app


def test_unhandled_exception_on_api_path_uses_the_error_envelope(failing_app):
    resp = failing_app.test_client().get('/api/_boom')
    assert resp.status_code == 500
    assert _json(resp) == {
        'status': 'error', 'error': 'Internal server error', 'error_code': 'SERVER_ERROR',
    }


def test_unhandled_exception_on_a_page_renders_error_html(failing_app):
    resp = failing_app.test_client().get('/_boom')
    assert resp.status_code == 500
    assert resp.content_type.startswith('text/html')
    body = resp.get_data(as_text=True)
    assert 'Something went wrong' in body
    assert 'secret detail' not in body


def test_unknown_api_path_uses_the_error_envelope(client):
    resp = client.get('/api/does-not-exist')
    assert resp.status_code == 404
    assert _json(resp) == {
        'status': 'error', 'error': 'Endpoint not found', 'error_code': 'NOT_FOUND',
    }


def test_unknown_page_redirects_to_login(client):
    resp = client.get('/no-such-page')
    assert resp.status_code == 302
    assert resp.headers['Location'].endswith('/login')


def test_wrong_method_uses_the_error_envelope(client):
    resp = client.delete('/api/health')
    assert resp.status_code == 405
    assert _json(resp) == {
        'status': 'error', 'error': 'Method not allowed', 'error_code': 'METHOD_NOT_ALLOWED',
    }
    assert 'GET' in resp.headers['Allow']


def test_test_apps_do_not_start_the_scheduler(app):
    assert not hasattr(app, 'scheduler')


def test_cors_wildcard_is_ignored_because_credentials_are_supported(monkeypatch):
    import app as app_module
    from config import Config

    monkeypatch.setattr(Config, 'CORS_ORIGINS', ['*', 'https://example.com'])
    assert app_module._cors_origins() == ['https://example.com']
    monkeypatch.setattr(Config, 'CORS_ORIGINS', ['http://localhost:5000'])
    assert app_module._cors_origins() == ['http://localhost:5000']
