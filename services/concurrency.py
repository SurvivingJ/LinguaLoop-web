"""Run independent blocking calls (Supabase round trips) concurrently."""
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, List

_pool = ThreadPoolExecutor(max_workers=16, thread_name_prefix='io')


def _new_pool_after_fork() -> None:
    global _pool
    _pool = ThreadPoolExecutor(max_workers=16, thread_name_prefix='io')


# gunicorn --preload forks workers from a master that may have used this pool:
# the child inherits its bookkeeping but not its threads, so it would queue
# work that never runs. Each child starts with a fresh pool.
os.register_at_fork(after_in_child=_new_pool_after_fork)


def run_parallel(*calls: Callable[[], Any]) -> List[Any]:
    """Run zero-argument callables concurrently; return results in call order.

    The first exception raised by any call propagates. Callables run outside
    the Flask request context, so capture clients and ids before calling
    (do not read ``g``, ``request`` or ``current_app`` inside them).
    """
    # Nested use from a pool thread runs inline: waiting on the same bounded
    # pool from inside it can deadlock once every worker is a waiter.
    if len(calls) <= 1 or threading.current_thread().name.startswith('io'):
        return [c() for c in calls]
    futures = [_pool.submit(c) for c in calls]
    return [f.result() for f in futures]
