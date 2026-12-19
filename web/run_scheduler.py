"""Run the nightly and hourly jobs in a process of their own.

For a second Railway service on the same repository, with start command
``python -m web.run_scheduler``. Set ``DISABLE_SCHEDULER=true`` on the web
service at the same time, so the jobs run here only.

Why: a job imports its module in the process that runs it, and the module
stays loaded. In the web worker that put SciPy (IRT calibration), wordfreq,
MeCab and the generation pipelines into the memory that serves learners, for
good (efficiency review 2026-12-19). Here they live in a process that serves
nothing.

The jobs are the table in web/scheduler.py; each still serialises itself
(advisory lock or idempotent upsert), so running this beside a web service
that has not yet set DISABLE_SCHEDULER is safe, just duplicated.
"""

from __future__ import annotations

import logging
import signal
import sys
import threading

logger = logging.getLogger(__name__)


def main(create_app=None, stop: threading.Event | None = None) -> int:
    from web.scheduler import scheduler_disabled, DISABLE_ENV
    if scheduler_disabled():
        logger.error('%s is set for this process: no jobs would run. Unset it on this service.',
                     DISABLE_ENV)
        return 1
    if create_app is None:
        from app import create_app  # builds the app; create_app starts the scheduler
    app = create_app()
    scheduler = getattr(app, 'scheduler', None)
    if scheduler is None:
        logger.error('scheduler did not start (see the log above)')
        return 1

    stop = stop or threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(sig, lambda *_: stop.set())
        except ValueError:  # not the main thread (tests)
            pass
    logger.info('scheduler process running; waiting for jobs')
    stop.wait()
    scheduler.shutdown(wait=False)
    logger.info('scheduler process stopped')
    return 0


if __name__ == '__main__':
    sys.exit(main())
