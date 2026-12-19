"""gunicorn --preload: hooks, warm-up config, and fork safety of shared state."""

import importlib
import os
import sys
import types

import pytest

from web import preload


# ---------------------------------------------------------------------------
# Config parsing
# ---------------------------------------------------------------------------

def test_parse_gloss_pairs():
    assert preload.parse_gloss_pairs('1:2, 3:2') == [(1, 2), (3, 2)]
    assert preload.parse_gloss_pairs('') == []
    assert preload.parse_gloss_pairs(None) == []
    # same-language pairs never localise; junk is skipped
    assert preload.parse_gloss_pairs('2:2,x,1:2:3,3:1') == [(3, 1)]


def test_parse_ids():
    assert preload.parse_ids('1, 3') == [1, 3]
    assert preload.parse_ids('a,,2') == [2]


# ---------------------------------------------------------------------------
# Warm-up
# ---------------------------------------------------------------------------

def test_warm_without_service_client_does_nothing():
    assert preload.warm_shared_caches(types.SimpleNamespace(supabase_service=None))['gloss_pools'] == []


def test_warm_loads_configured_pools_and_lexicons(monkeypatch):
    from services.vocabulary_ladder import definition_serving
    from services.vocabulary_ladder.deterministic import lexicon

    pools, lexicons = [], []
    monkeypatch.setattr(definition_serving, 'get_pool',
                        lambda db, s, g, timeout: pools.append((s, g)) or types.SimpleNamespace(ok=True))
    monkeypatch.setattr(lexicon, 'get_lexicon',
                        lambda db, lang: lexicons.append(lang) or types.SimpleNamespace(entries=[1]))
    monkeypatch.setenv('PRELOAD_GLOSS_POOLS', '1:2')
    monkeypatch.setenv('PRELOAD_LEXICON_LANGUAGES', '3')
    out = preload.warm_shared_caches(types.SimpleNamespace(supabase_service=object()))
    assert pools == [(1, 2)] and lexicons == [3]
    assert out['gloss_pools'] == ['1:2'] and out['lexicons'] == [3]


def test_warm_survives_a_failing_load(monkeypatch):
    from services.vocabulary_ladder import definition_serving

    def boom(*a, **k):
        raise RuntimeError('db down')
    monkeypatch.setattr(definition_serving, 'get_pool', boom)
    monkeypatch.setenv('PRELOAD_GLOSS_POOLS', '1:2')
    monkeypatch.setenv('PRELOAD_LEXICON_LANGUAGES', '')
    assert preload.warm_shared_caches(types.SimpleNamespace(supabase_service=object()))['gloss_pools'] == []


# ---------------------------------------------------------------------------
# Scheduler placement
# ---------------------------------------------------------------------------

def test_scheduler_flag(monkeypatch):
    monkeypatch.delenv(preload.SCHEDULER_IN_POST_FORK_ENV, raising=False)
    assert not preload.scheduler_starts_post_fork()
    monkeypatch.setenv(preload.SCHEDULER_IN_POST_FORK_ENV, '1')
    assert preload.scheduler_starts_post_fork()


def test_gunicorn_conf_hooks(monkeypatch):
    """Loading the config sets the flag; post_fork starts the scheduler, when_ready warms."""
    monkeypatch.delenv(preload.SCHEDULER_IN_POST_FORK_ENV, raising=False)
    fake_app = object()
    monkeypatch.setitem(sys.modules, 'wsgi', types.SimpleNamespace(app=fake_app))
    calls = []
    monkeypatch.setattr(preload, 'before_fork', lambda app: calls.append(('before_fork', app)))
    monkeypatch.setattr(preload, 'start_worker', lambda app: calls.append(('start_worker', app)))

    sys.modules.pop('gunicorn_conf_under_test', None)
    spec = importlib.util.spec_from_file_location(
        'gunicorn_conf_under_test',
        os.path.join(os.path.dirname(os.path.dirname(__file__)), 'gunicorn.conf.py'))
    conf = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(conf)
        assert os.environ[preload.SCHEDULER_IN_POST_FORK_ENV] == '1'
        conf.when_ready(server=None)
        conf.post_fork(server=None, worker=None)
    finally:
        os.environ.pop(preload.SCHEDULER_IN_POST_FORK_ENV, None)
    assert calls == [('before_fork', fake_app), ('start_worker', fake_app)]


def test_start_worker_starts_scheduler(monkeypatch):
    import web.scheduler as sched
    started = []
    monkeypatch.setattr(sched, 'init_scheduler', lambda app: started.append(app))
    monkeypatch.setattr(preload, 'warm_shared_caches', lambda app: {})
    preload.start_worker('app')
    assert started == ['app']


def test_before_fork_does_not_warm(monkeypatch):
    """gunicorn serves nothing until when_ready returns: the ~50 s word-list
    load must not run there (2026-12-19: the login page timed out after every
    restart)."""
    from services.supabase_factory import SupabaseFactory
    warmed = []
    monkeypatch.setattr(preload, 'warm_shared_caches', lambda app: warmed.append(app))
    monkeypatch.setattr(SupabaseFactory, 'forget_clients', classmethod(lambda cls: None))
    import gc
    try:
        preload.before_fork('app')
    finally:
        gc.unfreeze()
    assert warmed == []


def test_start_worker_warms_in_background_without_blocking(monkeypatch):
    import threading
    import web.scheduler as sched
    monkeypatch.setattr(sched, 'init_scheduler', lambda app: None)
    release = threading.Event()
    warmed = []

    def slow_warm(app):
        release.wait(5)
        warmed.append(app)
        return {}

    monkeypatch.setattr(preload, 'warm_shared_caches', slow_warm)
    preload.start_worker('app')  # returns while the warm-up is still waiting
    assert warmed == []
    release.set()
    for t in threading.enumerate():
        if t.name == 'preload-warm':
            t.join(5)
    assert warmed == ['app']


def test_procfile_preloads_with_config():
    root = os.path.dirname(os.path.dirname(__file__))
    with open(os.path.join(root, 'Procfile')) as f:
        line = f.read()
    assert '--preload' in line and '--config gunicorn.conf.py' in line


def test_procfile_runs_one_threaded_worker():
    """One worker holds every cache, client and language tool once; the app
    waits on the database, so threads serve it as well as processes
    (efficiency review 2026-12-19)."""
    root = os.path.dirname(os.path.dirname(__file__))
    with open(os.path.join(root, 'Procfile')) as f:
        line = f.read()
    assert '--workers 1 ' in line and '--worker-class gthread' in line and '--threads 16' in line


def test_lexicons_are_not_warmed_by_default(monkeypatch):
    from services.vocabulary_ladder import definition_serving
    from services.vocabulary_ladder.deterministic import lexicon

    lexicons = []
    monkeypatch.setattr(definition_serving, 'get_pool', lambda *a, **k: types.SimpleNamespace(ok=True))
    monkeypatch.setattr(lexicon, 'get_lexicon', lambda db, lang: lexicons.append(lang))
    monkeypatch.delenv('PRELOAD_LEXICON_LANGUAGES', raising=False)
    monkeypatch.setenv('PRELOAD_GLOSS_POOLS', '1:2')
    preload.warm_shared_caches(types.SimpleNamespace(supabase_service=object()))
    assert lexicons == []


def test_before_fork_minifies_static_files(monkeypatch):
    from services.supabase_factory import SupabaseFactory
    minified = []
    monkeypatch.setattr(preload, 'warm_minified_static', lambda app: minified.append(app) or 3)
    monkeypatch.setattr(SupabaseFactory, 'forget_clients', classmethod(lambda cls: None))
    import gc
    try:
        preload.before_fork('app')
    finally:
        gc.unfreeze()
    assert minified == ['app']


def test_limit_malloc_arenas_respects_settings(monkeypatch):
    monkeypatch.setenv('MALLOC_ARENA_MAX', '4')
    assert preload.limit_malloc_arenas() is False   # glibc already read the variable
    monkeypatch.delenv('MALLOC_ARENA_MAX')
    monkeypatch.setenv('LINGUADOJO_MALLOC_ARENAS', '0')
    assert preload.limit_malloc_arenas() is False   # switched off
    monkeypatch.setenv('LINGUADOJO_MALLOC_ARENAS', 'junk')
    preload.limit_malloc_arenas()                    # falls back to the default, never raises


# ---------------------------------------------------------------------------
# Fork safety
# ---------------------------------------------------------------------------

def _in_child(fn) -> int:
    """Run ``fn`` in a forked child; its exit status (0 = fn returned True)."""
    pid = os.fork()
    if pid == 0:  # pragma: no cover - runs in the child
        import signal
        signal.alarm(10)  # a hang in the child kills it (SIGALRM) instead of the suite
        code = 1
        try:
            code = 0 if fn() else 2
        finally:
            os._exit(code)
    _, status = os.waitpid(pid, 0)
    return os.waitstatus_to_exitcode(status)


@pytest.mark.skipif(not hasattr(os, 'fork'), reason='needs fork')
def test_run_parallel_works_in_a_forked_child():
    import threading
    from services import concurrency
    from services.concurrency import run_parallel
    # Parent fills the pool so every thread exists and sits idle: the child
    # inherits an idle count of 16 and no threads, which is the hang.
    barrier = threading.Barrier(16)
    assert run_parallel(*[(lambda: barrier.wait(5)) for _ in range(16)])
    assert concurrency._pool._idle_semaphore._value >= 2
    assert _in_child(lambda: run_parallel(lambda: 3, lambda: 4) == [3, 4]) == 0


@pytest.mark.skipif(not hasattr(os, 'fork'), reason='needs fork')
def test_gloss_pool_executor_is_rebuilt_in_child():
    from services.vocabulary_ladder import definition_serving as ds
    parent_executor = ds._pool_executor()
    assert parent_executor.submit(lambda: 5).result(timeout=5) == 5

    def child():
        return ds._executor is None and ds._pool_executor().submit(lambda: 6).result(timeout=5) == 6
    assert _in_child(child) == 0


def test_forget_clients_drops_every_lease_and_idle_client():
    from services.supabase_factory import SupabaseFactory, _PerThreadClient

    built = []

    def build(timeout):
        client = types.SimpleNamespace(n=len(built))
        built.append(client)
        return client

    proxy = _PerThreadClient(build)
    first = proxy._client()
    proxy._idle.append(types.SimpleNamespace(n='idle'))
    saved = (SupabaseFactory._anon_client, SupabaseFactory._service_client, SupabaseFactory._auth_client)
    SupabaseFactory._anon_client = proxy
    try:
        SupabaseFactory.forget_clients()
        assert proxy._idle == []
        assert proxy._client() is not first
        assert len(built) == 2
    finally:
        SupabaseFactory._anon_client, SupabaseFactory._service_client, SupabaseFactory._auth_client = saved
