"""Static text files are compressed once per version, not per response."""

import gzip

import pytest
from flask import Flask, render_template_string, url_for

from services import static_assets as sa

BIG_JS = 'const  x = 1;\n' + '\n'.join(f'window.v{i} = "{i * 7919}";' for i in range(400))
BIG_JSON = '{"items": [' + ','.join(f'{{"id": {i}, "text": "word {i}"}}' for i in range(400)) + ']}'


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.delenv('STATIC_MINIFY', raising=False)
    monkeypatch.delenv('STATIC_COMPRESSED_CACHE_MB', raising=False)
    for cache in (sa._minified, sa._compressed, sa._minified_etags, sa._module_assets_cache, sa._hashes):
        cache.clear()
    sa._compressed_bytes = 0
    for d in ('js', 'data', 'img', 'vendor'):
        (tmp_path / d).mkdir()
    (tmp_path / 'js' / 'app.js').write_text(BIG_JS)
    (tmp_path / 'js' / 'tiny.js').write_text('let a = 1;')
    (tmp_path / 'data' / 'big.json').write_text(BIG_JSON)
    (tmp_path / 'vendor' / 'lib.min.js').write_text(BIG_JS)
    (tmp_path / 'img' / 'p.png').write_bytes(b'\x89PNG' + b'0' * 4000)
    a = Flask(__name__, static_folder=str(tmp_path), static_url_path='/static')
    sa.init_static_assets(a)
    yield a
    for cache in (sa._minified, sa._compressed, sa._minified_etags, sa._module_assets_cache, sa._hashes):
        cache.clear()
    sa._compressed_bytes = 0


@pytest.mark.parametrize('header,expected', [
    ('gzip, deflate, br', 'br'),
    ('gzip', 'gzip'),
    ('br;q=0, gzip', 'gzip'),
    ('*', 'br'),
    ('identity', None),
    ('', None),
])
def test_pick_encoding(header, expected):
    assert sa.pick_encoding(header) == expected


def test_minified_js_is_served_compressed_once(app, monkeypatch):
    calls = []
    real = sa._encode
    monkeypatch.setattr(sa, '_encode', lambda body, enc: calls.append(enc) or real(body, enc))
    client = app.test_client()
    for _ in range(3):
        resp = client.get('/static/js/app.js', headers={'Accept-Encoding': 'gzip'})
        assert resp.headers['Content-Encoding'] == 'gzip'
        body = gzip.decompress(resp.get_data()).decode()
        assert 'const x=1' in body
    assert calls == ['gzip']


def test_plain_text_files_are_compressed_and_revalidate(app):
    client = app.test_client()
    resp = client.get('/static/data/big.json', headers={'Accept-Encoding': 'br'})
    assert resp.headers['Content-Encoding'] == 'br'
    assert 'Accept-Encoding' in resp.headers['Vary']
    again = client.get('/static/data/big.json', headers={'Accept-Encoding': 'br',
                                                          'If-None-Match': resp.headers['ETag']})
    assert again.status_code == 304


def test_no_accept_encoding_serves_plain_bytes(app):
    client = app.test_client()
    resp = client.get('/static/data/big.json', headers={'Accept-Encoding': 'identity'})
    assert 'Content-Encoding' not in resp.headers
    assert resp.get_data(as_text=True) == BIG_JSON
    minified = client.get('/static/js/app.js', headers={'Accept-Encoding': 'identity'})
    assert 'Content-Encoding' not in minified.headers and 'const x=1' in minified.get_data(as_text=True)


def test_small_and_binary_files_use_the_plain_view(app):
    client = app.test_client()
    assert 'Content-Encoding' not in client.get('/static/js/tiny.js', headers={'Accept-Encoding': 'gzip'}).headers
    assert 'Content-Encoding' not in client.get('/static/img/p.png', headers={'Accept-Encoding': 'gzip'}).headers


def test_a_changed_file_is_compressed_again(app, tmp_path):
    client = app.test_client()
    first = gzip.decompress(client.get('/static/data/big.json', headers={'Accept-Encoding': 'gzip'}).get_data())
    (tmp_path / 'data' / 'big.json').write_text(BIG_JSON.replace('word', 'term'))
    second = gzip.decompress(client.get('/static/data/big.json', headers={'Accept-Encoding': 'gzip'}).get_data())
    assert b'word 1' in first and b'term 1' in second


def test_budget_caps_the_kept_bytes(app, monkeypatch):
    monkeypatch.setenv('STATIC_COMPRESSED_CACHE_MB', '0')
    resp = app.test_client().get('/static/data/big.json', headers={'Accept-Encoding': 'gzip'})
    assert resp.headers['Content-Encoding'] == 'gzip'      # still compressed
    assert sa._compressed_bytes == 0                       # but not kept


def test_warm_compresses_minified_files(app):
    sa.warm_minified(app)
    assert sa.warm_compressed(app) >= 1
    assert set(sa._compressed['js/app.js'][2]) == {'br', 'gzip'}


def test_freeze_builds_import_maps_once(app, tmp_path, monkeypatch):
    (tmp_path / 'js' / 'm').mkdir()
    (tmp_path / 'js' / 'm' / 'a.js').write_text("import './b.js';\n")
    (tmp_path / 'js' / 'm' / 'b.js').write_text('export const b = 1;\n')
    builds = []
    real = sa._build_module_assets
    monkeypatch.setattr(sa, '_build_module_assets', lambda *a: builds.append(a[1:]) or real(*a))
    sa.freeze(app)
    with app.test_request_context():
        one = sa.module_assets(app, 'js/m', 'a.js')
        two = sa.module_assets(app, 'js/m', 'a.js')
        assert url_for('static', filename='js/m/b.js').endswith(sa.file_version(app, 'js/m/b.js'))
        render_template_string('{{ module_assets("js/m", "a.js").entry }}')
    assert one is two and builds == [('js/m', 'a.js')]


def test_without_freeze_import_maps_follow_the_disk(app, tmp_path):
    (tmp_path / 'js' / 'm').mkdir()
    (tmp_path / 'js' / 'm' / 'a.js').write_text('export const a = 1;\n')
    with app.test_request_context():
        before = sa.module_assets(app, 'js/m', 'a.js')['entry']
        (tmp_path / 'js' / 'm' / 'a.js').write_text('export const a = 2;\n')
        after = sa.module_assets(app, 'js/m', 'a.js')['entry']
    assert before != after
