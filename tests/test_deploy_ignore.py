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
              'data/particle_drill', 'package.json']
    wrongly = [p for p in needed if _ignored(p, patterns)]
    assert not wrongly, wrongly


def test_non_runtime_data_stays_out_of_the_deploy():
    # Authoring sources (built output ships in static/data/), seed bundles
    # and run artefacts: read only by scripts/, never at runtime. The
    # classifier/counter curation dirs are build-script inputs the same way.
    # data/particle_drill is the opposite case and is pinned as needed above.
    non_runtime = ['data/grammar_drills', 'data/idioms', 'data/offline_tests',
                   'data/language_packs', 'data/topics', 'data/zh_segmentation',
                   'data/fixtures', 'data/backups', 'data/transcript_cleanup',
                   'data/token_map_repair', 'data/sense_linking_fixes',
                   'data/transcript_fixes', 'data/sentence_resegment',
                   'data/question_audit', 'data/classifier_curation',
                   'data/counter_curation', 'migrations']
    for name in ('.slugignore', '.dockerignore'):
        patterns = _entries(name)
        shipped = [p for p in non_runtime if not _ignored(p, patterns)]
        assert not shipped, f'{name} ships non-runtime {shipped}'


def test_every_scheduled_job_ships_with_the_app():
    # The scheduler imports a job when it fires and only logs a failure, so a
    # target left out of the deploy stops running without anyone noticing.
    from web.scheduler import JOBS
    for name in ('.slugignore', '.dockerignore'):
        patterns = _entries(name)
        for job in JOBS:
            path = job.target.split(':')[0].replace('.', '/') + '.py'
            assert (ROOT / path).is_file(), path
            assert not _ignored(path, patterns), f'{job.id}: {path} is excluded by {name}'


def test_no_wheel_is_committed():
    assert not list(ROOT.glob('*.whl')), 'install packages by version from requirements.txt'
