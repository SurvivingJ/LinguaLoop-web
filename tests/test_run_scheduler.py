"""web/run_scheduler.py: the jobs in a process of their own."""

import threading
import types

from web import run_scheduler


def test_refuses_when_scheduler_disabled(monkeypatch):
    monkeypatch.setenv('DISABLE_SCHEDULER', 'true')
    assert run_scheduler.main(create_app=lambda: None) == 1


def test_fails_when_scheduler_did_not_start(monkeypatch):
    monkeypatch.delenv('DISABLE_SCHEDULER', raising=False)
    assert run_scheduler.main(create_app=lambda: types.SimpleNamespace()) == 1


def test_runs_until_stopped_then_shuts_down(monkeypatch):
    monkeypatch.delenv('DISABLE_SCHEDULER', raising=False)
    shut = []
    app = types.SimpleNamespace(scheduler=types.SimpleNamespace(shutdown=lambda wait: shut.append(wait)))
    stop = threading.Event()
    stop.set()
    assert run_scheduler.main(create_app=lambda: app, stop=stop) == 0
    assert shut == [False]
