"""The Docker build context (.dockerignore) leaves out what .slugignore leaves out,
and never what the app needs at runtime."""

import fnmatch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _entries(name):
    lines = (ROOT / name).read_text(encoding='utf-8').splitlines()
    return [ln.strip() for ln in lines if ln.strip() and not ln.lstrip().startswith('#')]


def _ignored(path, patterns):
    return any(path == p or path.startswith(p.rstrip('/') + '/') or fnmatch.fnmatch(path, p)
               for p in patterns)


def test_dockerignore_mirrors_slugignore():
    missing = set(_entries('.slugignore')) - set(_entries('.dockerignore'))
    assert not missing, f'.dockerignore lacks {sorted(missing)}'


def test_runtime_files_stay_in_the_build_context():
    patterns = _entries('.dockerignore')
    needed = ['requirements.txt', 'Procfile', 'gunicorn.conf.py', 'wsgi.py', 'app.py',
              'config.py', 'services/llm_service.py', 'routes', 'web/security.py',
              'middleware/auth.py', 'templates/base.html', 'static/js/pages/base.js',
              'data/lexicon', 'data/fsrs/fsrs45_params.json', 'data/collocations',
              'data/classifier_curation', 'data/counter_curation', 'package.json']
    wrongly = [p for p in needed if _ignored(p, patterns)]
    assert not wrongly, wrongly


def test_no_wheel_is_committed():
    assert not list(ROOT.glob('*.whl')), 'install packages by version from requirements.txt'
