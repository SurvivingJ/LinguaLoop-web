"""Finishing touches of the Ink and Lacquer redesign (ADR-081, TASK-1344):
install as an app (manifest, icons, Me row and sheet), paper and lacquer
grain, and page transitions."""
import json
import os
import struct

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding='utf-8') as fh:
        return fh.read()


def png_size(path):
    with open(path, 'rb') as fh:
        head = fh.read(24)
    assert head[:8] == b'\x89PNG\r\n\x1a\n', path
    return struct.unpack('>II', head[16:24])


def test_icons_exist_at_their_sizes():
    sizes = {
        'icon-192.png': (192, 192),
        'icon-512.png': (512, 512),
        'icon-maskable-512.png': (512, 512),
        'apple-touch-icon.png': (180, 180),
        'favicon-64.png': (64, 64),
    }
    for name, size in sizes.items():
        assert png_size(os.path.join(ROOT, 'static', 'icons', name)) == size, name


def test_base_head_links_the_manifest_and_icons():
    base = read('templates', 'base.html')
    assert "<link rel=\"manifest\" href=\"{{ url_for('web_manifest') }}\">" in base
    assert 'icons/apple-touch-icon.png' in base
    assert 'apple-mobile-web-app-capable' in base
    assert '🎓' not in base


def test_grain_and_transitions_css():
    css = read('static', 'css', 'styles.css')
    assert "html[data-grain='on'] body::before" in css
    assert "html[data-grain='on'][data-bs-theme='dark'] body::before" in css
    assert '@view-transition {\n  navigation: auto;' in css
    # reduced motion turns page transitions off
    tail = css[css.index('@media (prefers-reduced-motion: reduce) {\n  @view-transition'):]
    assert 'navigation: none' in tail[:120]
    head = read('static', 'js', 'pages', 'base-head.js')
    assert "html.setAttribute('data-grain', stored('ld-grain') === 'off' ? 'off' : 'on')" in head


def test_me_settings_offers_grain_and_install():
    me = read('templates', 'profile.html')
    assert 'id="meGrain"' in me
    assert 'id="meInstallRow"' in me and 'data-bs-target="#ldInstallSheet"' in me
    assert 'id="ldInstallSheet"' in me and 'id="ldInstallNow" hidden' in me
    assert 'js/pages/install-sheet.js' in me


def test_install_strings_in_every_locale():
    keys = {k for k in json.loads(read('static', 'i18n', 'en.json')) if k.startswith('install.')}
    assert len(keys) == 15
    for lang in ('es', 'ja', 'zh'):
        loc = json.loads(read('static', 'i18n', f'{lang}.json'))
        assert keys <= set(loc), lang


def test_manifest_route(client):
    resp = client.get('/manifest.webmanifest')
    assert resp.status_code == 200
    assert resp.mimetype == 'application/manifest+json'
    body = resp.get_json(force=True)
    assert body['name'] == 'LinguaDojo'
    assert body['display'] == 'standalone'
    assert body['start_url'] == '/session'
    purposes = [i.get('purpose', 'any') for i in body['icons']]
    assert 'maskable' in purposes
    for icon in body['icons']:
        assert client.get(icon['src']).status_code == 200, icon['src']


def test_pages_link_the_manifest(client):
    html = client.get('/profile').get_data(as_text=True)
    assert '<link rel="manifest" href="/manifest.webmanifest">' in html
    assert 'id="ldInstallSheet"' in html
