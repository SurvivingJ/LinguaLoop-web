"""Our own JS/CSS are served minified; everything else is served as before."""

import pytest
from flask import Flask, url_for

from services import static_assets as sa

JS = "// a comment that goes\nconst  greeting = `keep   ${ 'these' }   spaces`;\n/* block */ window.x = /a  b/g;\n"
CSS = "/* comment */\n.a  {\n  color : red ;\n}\n"


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.delenv('STATIC_MINIFY', raising=False)
    sa._minified.clear()
    (tmp_path / 'js').mkdir()
    (tmp_path / 'css').mkdir()
    (tmp_path / 'vendor').mkdir()
    (tmp_path / 'i18n').mkdir()
    (tmp_path / 'js' / 'app.js').write_text(JS)
    (tmp_path / 'js' / 'lib.min.js').write_text(JS)
    (tmp_path / 'css' / 'site.css').write_text(CSS)
    (tmp_path / 'vendor' / 'v.js').write_text(JS)
    (tmp_path / 'i18n' / 'en.json').write_text('{ "a" : 1 }')
    a = Flask(__name__, static_folder=str(tmp_path), static_url_path='/static')
    sa.init_static_assets(a)
    yield a
    sa._minified.clear()


def _versioned(app, filename):
    with app.test_request_context():
        return url_for('static', filename=filename)


def test_own_js_is_minified_and_long_cached(app):
    resp = app.test_client().get(_versioned(app, 'js/app.js'))
    body = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert 'comment' not in body and 'block' not in body
    assert '`keep   ${ \'these\' }   spaces`' in body and '/a  b/g' in body
    assert 'javascript' in resp.mimetype
    assert resp.cache_control.max_age == sa.ONE_YEAR and resp.cache_control.public
    assert resp.headers.get('ETag')


def test_own_css_is_minified(app):
    body = app.test_client().get('/static/css/site.css').get_data(as_text=True)
    assert body == '.a{color:red}'


def test_unversioned_request_keeps_revalidation(app):
    resp = app.test_client().get('/static/js/app.js')
    assert resp.cache_control.no_cache and not resp.cache_control.max_age


def test_etag_gives_304(app):
    client = app.test_client()
    first = client.get('/static/js/app.js')
    again = client.get('/static/js/app.js', headers={'If-None-Match': first.headers['ETag']})
    assert again.status_code == 304


@pytest.mark.parametrize('path', ['vendor/v.js', 'js/lib.min.js', 'i18n/en.json'])
def test_other_files_are_served_untouched(app, path):
    resp = app.test_client().get('/static/' + path)
    assert resp.status_code == 200
    original = (app.static_folder + '/' + path)
    assert resp.get_data() == open(original, 'rb').read()


def test_switch_off_serves_the_source(app, monkeypatch):
    monkeypatch.setenv('STATIC_MINIFY', '0')
    resp = app.test_client().get('/static/js/app.js')
    assert resp.status_code == 200 and resp.get_data(as_text=True) == JS


def test_a_minifier_failure_serves_the_source(app, monkeypatch):
    def boom(*_a):
        raise ValueError('bad input')
    monkeypatch.setattr(sa, 'minify_source', boom)
    resp = app.test_client().get('/static/js/app.js')
    assert resp.status_code == 200 and resp.get_data(as_text=True) == JS


def test_missing_file_is_404(app):
    assert app.test_client().get('/static/js/nope.js').status_code == 404


def test_warm_up_fills_the_cache_once(app):
    assert sa.warm_minified(app) == 2          # js/app.js, css/site.css
    assert set(sa._minified) == {'js/app.js', 'css/site.css'}


def test_a_changed_file_is_minified_again(app):
    client = app.test_client()
    client.get('/static/js/app.js')
    path = app.static_folder + '/js/app.js'
    with open(path, 'w') as fh:
        fh.write('const  changed = 1;\n')
    import os
    os.utime(path, ns=(1, 1))                  # a new mtime invalidates the hash cache
    assert client.get('/static/js/app.js').get_data(as_text=True) == 'const changed=1;'
