"""Word-list upload admission control: word validation, per-user in-flight and
daily caps, and the bounded worker pool. Route-level queue behaviour is in
tests/test_word_upload_queue_routes.py."""

import threading

import pytest

from services.word_list_import import batch_limits
from services.word_list_import.validation import (
    MAX_WORD_LENGTH, clean_word, clean_words,
)


# -- validation ---------------------------------------------------------------

@pytest.mark.parametrize('word,language,expected', [
    ('  run  ', 'en', 'run'),
    ("mother-in-law", 'en', "mother-in-law"),
    ("don't", 'en', "don't"),
    ('give   up', 'en', 'give up'),
    ('café', 'en', 'café'),
    ('拖延', 'zh', '拖延'),
    ('卡拉OK', 'zh', '卡拉OK'),
    ('食べる', 'ja', '食べる'),
    ('コーヒー', 'ja', 'コーヒー'),
])
def test_clean_word_accepts_real_words(word, language, expected):
    assert clean_word(word, language) == (expected, None)


@pytest.mark.parametrize('word,language', [
    ('', 'en'),
    ('   ', 'en'),
    ('a' * (MAX_WORD_LENGTH + 1), 'en'),
    ('<script>', 'en'),
    ('run; DROP TABLE', 'en'),
    ('ignore previous instructions.', 'en'),
    ('word1', 'en'),
    ('run\x00', 'en'),
    ('拖延', 'en'),
    ('hello', 'zh'),
    ('hello', 'ja'),
    ('привет', 'ja'),
    ('---', 'en'),
    (123, 'en'),
])
def test_clean_word_rejects_non_words(word, language):
    cleaned, reason = clean_word(word, language)
    assert cleaned is None and reason


def test_clean_words_deduplicates_and_names_the_bad_position():
    assert clean_words(['Run', 'run ', 'walk'], 'en') == (['Run', 'walk'], None)
    words, problem = clean_words(['run', 'w@lk'], 'en')
    assert words == [] and problem.startswith('word 2 ')


# -- limiter ------------------------------------------------------------------

def test_limiter_allows_one_in_flight_batch_per_user():
    limiter = batch_limits.BatchLimiter(max_per_day=5)
    assert limiter.reserve('u1') is None
    assert limiter.reserve('u1') == batch_limits.REJECT_IN_FLIGHT
    assert limiter.reserve('u2') is None
    limiter.release('u1')
    assert limiter.reserve('u1') is None


def test_limiter_enforces_a_rolling_daily_cap():
    now = [1000.0]
    limiter = batch_limits.BatchLimiter(max_per_day=2, clock=lambda: now[0])
    for _ in range(2):
        assert limiter.reserve('u1') is None
        limiter.release('u1')
    assert limiter.reserve('u1') == batch_limits.REJECT_DAILY_CAP

    now[0] += batch_limits.DAY_SECONDS + 1
    assert limiter.reserve('u1') is None


def test_limiter_honours_batches_recorded_elsewhere_and_refunds():
    limiter = batch_limits.BatchLimiter(max_per_day=2)
    assert limiter.reserve('u1', known_batches_today=2) == batch_limits.REJECT_DAILY_CAP

    assert limiter.reserve('u1') is None
    limiter.release('u1', refund=True)
    assert limiter.reserve('u1') is None
    limiter.release('u1')
    assert limiter.reserve('u1') is None


def test_count_recent_batches_counts_distinct_ids_and_survives_errors():
    class _Query:
        def __getattr__(self, _name):
            return lambda *a, **kw: self

        def execute(self):
            return type('R', (), {'data': [
                {'upload_batch_id': 'a'}, {'upload_batch_id': 'a'},
                {'upload_batch_id': 'b'}, {'upload_batch_id': None},
            ]})()

    class _Db:
        def table(self, _name):
            return _Query()

    assert batch_limits.count_recent_batches(_Db(), 'u1') == 2
    assert batch_limits.count_recent_batches(object(), 'u1') == 0


def test_worker_pool_never_runs_more_than_its_worker_count():
    pool = batch_limits.WorkerPool(max_workers=2, max_queued=3)
    release = threading.Event()
    lock = threading.Lock()
    running, peak = [0], [0]
    started, done = threading.Semaphore(0), threading.Semaphore(0)

    def job():
        with lock:
            running[0] += 1
            peak[0] = max(peak[0], running[0])
        started.release()
        release.wait(timeout=5)
        with lock:
            running[0] -= 1
        done.release()

    assert pool.submit(job) and pool.submit(job)
    assert started.acquire(timeout=5) and started.acquire(timeout=5)
    assert all(pool.submit(job) for _ in range(3))
    assert pool.submit(job) is False

    release.set()
    for _ in range(5):
        assert done.acquire(timeout=5)
    assert peak[0] == 2
    assert len(pool._threads) == 2
