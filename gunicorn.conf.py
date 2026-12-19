"""gunicorn settings that need code (the Procfile keeps the command-line flags).

With ``--preload`` the app is built once, in the master, and the workers are
forked from it. Two hooks follow from that:

* ``when_ready`` (master, before the first worker): drop the master's
  connections and freeze what is in memory. It must stay quick: gunicorn
  starts no worker, so serves nothing, until it returns (web/preload.py).
* ``post_fork`` (each worker): start APScheduler there, and warm the big
  read-only word lists on a background thread. A scheduler started in
  the master would not survive the fork (threads do not), and the master must
  not run jobs itself. Each job serialises itself across processes
  (web/scheduler.py); with the single worker in the Procfile there is one
  scheduler anyway, and DISABLE_SCHEDULER=true hands the jobs to a separate
  process (web/run_scheduler.py).

Loading this file also caps glibc's malloc arenas (web/preload.py
``limit_malloc_arenas``) before any thread exists: threaded Python otherwise
grows an arena per busy thread and keeps their freed memory.
"""

import os

from web.preload import SCHEDULER_IN_POST_FORK_ENV, limit_malloc_arenas

# Read by create_app (app.py): leave the scheduler to post_fork.
os.environ[SCHEDULER_IN_POST_FORK_ENV] = '1'

limit_malloc_arenas()


def when_ready(server):
    from wsgi import app
    from web.preload import before_fork
    before_fork(app)


def post_fork(server, worker):
    from wsgi import app
    from web.preload import start_worker
    start_worker(app)
