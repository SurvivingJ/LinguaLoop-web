"""Dual Translation remediation infrastructure — TASK-731.

Covers the two backend halves of the fix:

  1. The nightly synthesis job is actually REGISTERED with APScheduler, at a
     slot that does not overlap the 04:00-04:15 chain. Before TASK-731 the
     codebase documented this job as "the nightly job" but nothing scheduled
     it, so `dt_error_profile_entry` sat empty against live
     `dt_error_instance` rows and no card was ever built.
  2. The job serialises itself across gunicorn workers on a Postgres advisory
     lock with a key distinct from the Study-Plan and IRT jobs.

(The end-to-end pass over card materialisation, the dt_cards migration checks
and the cloze answer-leak guard lived here too; they went with the card queue
when ADR-062 part 1 retired it on 2026-12-18.)

Convention note (TASK-729): a happy-path assertion is not evidence a guard
fires. Each guard here is tested by its NEGATIVE case — the lock test asserts
`run` is never called when the lock is held, the release test asserts the
unlock happens on the exception path, and the schedule test asserts the
non-overlap rather than merely that some job exists.
"""

import re
from datetime import datetime, timezone
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------

class _FakeResult:
    def __init__(self, data):
        self.data = data


class _FakeQuery:
    """Chainable stand-in for supabase-py's query builder, matching the
    ``_FakeQuery`` in test_dual_translation_routes.py."""

    def __init__(self, data, recorder, table_name):
        self._data = data
        self._recorder = recorder
        self._table_name = table_name

    def select(self, *a, **k):
        return self

    def eq(self, *a, **k):
        return self

    def gte(self, *a, **k):
        return self

    def in_(self, *a, **k):
        return self

    def or_(self, *a, **k):
        return self

    def order(self, *a, **k):
        return self

    def limit(self, *a, **k):
        return self

    def range(self, *a, **k):
        return self

    def lte(self, *a, **k):
        return self

    def insert(self, payload):
        self._recorder.append(('insert', self._table_name, payload))
        return self

    def update(self, payload):
        self._recorder.append(('update', self._table_name, payload))
        return self

    def upsert(self, payload, **k):
        self._recorder.append(('upsert', self._table_name, payload))
        return self

    def execute(self):
        return _FakeResult(self._data)


class _FakeRpc:
    def __init__(self, data):
        self._data = data

    def execute(self):
        return _FakeResult(self._data)


class _FakeDB:
    def __init__(self, tables):
        self._tables = tables
        self.calls = []
        self.rpc_calls = []
        self.rpc_returns = {}

    def table(self, name):
        return _FakeQuery(self._tables.get(name, []), self.calls, name)

    def rpc(self, name, params):
        # supabase-py's rpc() returns a builder that must be .execute()d.
        # Returning a bare result here would make every lock call raise
        # AttributeError and silently take the helper's fail-open path — which
        # is exactly the false green this suite is meant to prevent.
        self.rpc_calls.append(name)
        return _FakeRpc(self.rpc_returns.get(name, [True]))


# ===========================================================================
# 1. The job is scheduled — and does not collide with the 04:00-04:15 chain
# ===========================================================================

class TestSchedulerRegistration:
    """The regression this whole task exists for: `_initialize_scheduler` must
    actually register the DT synthesis job."""

    def _jobs(self):
        """Register the real scheduler against a stub app and return its jobs.

        Uses APScheduler's own registry rather than parsing app.py, so a job
        that is written but (say) never reached still fails this test.
        """
        from apscheduler.schedulers.background import BackgroundScheduler
        import app as app_module

        captured = {}

        class _StubLogger:
            def info(self, *a, **k):
                pass

            def warning(self, *a, **k):
                pass

            def exception(self, *a, **k):
                pass

            def error(self, *a, **k):
                pass

        class _StubApp:
            logger = _StubLogger()

        stub = _StubApp()

        # Keep the scheduler from actually firing anything.
        real_start = BackgroundScheduler.start
        BackgroundScheduler.start = lambda self, *a, **k: captured.setdefault('sched', self)
        try:
            app_module._initialize_scheduler(stub)
        finally:
            BackgroundScheduler.start = real_start

        return {j.id: j for j in stub.scheduler.get_jobs()}

    def test_dt_synthesis_job_is_registered(self, monkeypatch):
        monkeypatch.delenv('DISABLE_SCHEDULER', raising=False)
        jobs = self._jobs()
        assert 'dt_error_synthesis_nightly' in jobs, (
            'DT nightly synthesis is not registered with APScheduler. This is '
            'the TASK-731 regression: routes/dual_translation.py documents it '
            'as "the nightly job" but nothing ran it, so no error cluster was '
            'ever promoted and no dt_card was ever built.'
        )

    def test_dt_synthesis_runs_before_the_04xx_chain(self, monkeypatch):
        """03:50, ahead of IRT (04:00) through queue-drain (04:15). The window
        matters: promotions must land before the morning's first GET /next."""
        monkeypatch.delenv('DISABLE_SCHEDULER', raising=False)
        jobs = self._jobs()

        def hhmm(job_id):
            fields = {f.name: str(f) for f in jobs[job_id].trigger.fields}
            return int(fields['hour']), int(fields['minute'])

        dt_hour, dt_minute = hhmm('dt_error_synthesis_nightly')
        assert (dt_hour, dt_minute) == (3, 50)

        # Strictly earlier than every job in the 04:xx chain.
        for other in (
            'irt_calibration_nightly',
            'exercise_time_estimate_refresh',
            'slug_health_nightly',
            'generation_queue_drain_nightly',
        ):
            assert (dt_hour, dt_minute) < hhmm(other), f'overlaps {other}'

    def test_disable_scheduler_still_honoured(self, monkeypatch):
        """The opt-out must keep working — tests and CLI runs rely on it."""
        import app as app_module

        monkeypatch.setenv('DISABLE_SCHEDULER', 'true')

        class _StubLogger:
            def info(self, *a, **k):
                pass

        class _StubApp:
            logger = _StubLogger()

        stub = _StubApp()
        app_module._initialize_scheduler(stub)
        assert not hasattr(stub, 'scheduler')


# ===========================================================================
# 2. Cross-worker advisory lock
# ===========================================================================

class TestSynthesisAdvisoryLock:

    def test_skips_entirely_when_another_worker_holds_the_lock(self, monkeypatch):
        """The guard's negative case: a held lock must prevent the sweep from
        running at all, not merely log something."""
        from scripts import dt_nightly_synthesis as mod

        db = _FakeDB({})
        db.rpc_returns['pg_try_advisory_lock_for_dt_synthesis'] = [False]
        monkeypatch.setattr(mod, 'get_supabase_admin', lambda: db)

        ran = []
        monkeypatch.setattr(mod, 'run', lambda *a, **k: ran.append(True) or [])

        summary = mod.run_nightly_synthesis()

        assert summary == {'skipped': True, 'reason': 'lock_held'}
        assert ran == [], 'synthesis ran despite the advisory lock being held'
        # Nothing to unlock — we never took it.
        assert 'pg_advisory_unlock_for_dt_synthesis' not in db.rpc_calls

    def test_runs_and_summarises_when_the_lock_is_free(self, monkeypatch):
        from scripts import dt_nightly_synthesis as mod

        db = _FakeDB({})
        db.rpc_returns['pg_try_advisory_lock_for_dt_synthesis'] = [True]
        monkeypatch.setattr(mod, 'get_supabase_admin', lambda: db)
        monkeypatch.setattr(mod, 'run', lambda *a, **k: [
            {'remediation_status': 'queued'},
            {'remediation_status': 'monitoring'},
        ])

        summary = mod.run_nightly_synthesis()

        assert summary['skipped'] is False
        assert summary['profile_rows'] == 2
        assert summary['queued'] == 1
        assert 'pg_advisory_unlock_for_dt_synthesis' in db.rpc_calls

    def test_lock_is_released_even_when_the_sweep_raises(self, monkeypatch):
        """A crash mid-sweep must not strand the lock — otherwise every later
        night silently no-ops on a lock nobody holds a session for."""
        from scripts import dt_nightly_synthesis as mod

        db = _FakeDB({})
        db.rpc_returns['pg_try_advisory_lock_for_dt_synthesis'] = [True]
        monkeypatch.setattr(mod, 'get_supabase_admin', lambda: db)

        def _boom(*a, **k):
            raise RuntimeError('synthesis blew up')

        monkeypatch.setattr(mod, 'run', _boom)

        with pytest.raises(RuntimeError):
            mod.run_nightly_synthesis()

        assert 'pg_advisory_unlock_for_dt_synthesis' in db.rpc_calls

    def test_falls_through_when_the_lock_rpc_is_not_deployed(self, monkeypatch):
        """Same fail-open shape as the study-plan and IRT helpers: a missing
        RPC must not stop the sweep, because the upsert is idempotent."""
        from scripts import dt_nightly_synthesis as mod

        class _NoRpcDB(_FakeDB):
            def rpc(self, name, params):
                raise RuntimeError('function does not exist')

        db = _NoRpcDB({})
        monkeypatch.setattr(mod, 'get_supabase_admin', lambda: db)
        monkeypatch.setattr(mod, 'run', lambda *a, **k: [])

        summary = mod.run_nightly_synthesis()
        assert summary['skipped'] is False


# ===========================================================================
# TASK-851: profile-row taxonomy_version stamping + legacy-slug guard
# (gated on Config.DT_TAXONOMY_COLUMNS; flag OFF must be byte-identical)
# ===========================================================================

_V6_TAXONOMY = {'pairs': {
    'en-zh': {'subtypes': ['word_choice', 'measure_word']},
    'ja': {'subtypes': ['particle_choice', 'word_choice']},
}}


def _synthesis_tables(*subtypes):
    return {
        'dt_error_instance': [
            {'submission_id': 1, 'subtype': s, 'severity': 'major',
             'is_mistake': False, 'created_at': '2026-10-03T12:00:00+00:00'}
            for s in subtypes
        ],
        'dt_submission': [{'id': 1, 'user_id': 'u1', 'l1_language_id': 2, 'passage_id': 9}],
        'dt_passage': [{'id': 9, 'l2_language_id': 1}],
    }


def _profile_row(subtype='word_choice'):
    return {'user_id': 'u1', 'l1_language_id': 2, 'l2_language_id': 1,
            'subtype': subtype, 'count': 3, 'severity_rank': 6.0,
            'trend': [], 'remediation_status': 'queued'}


_SINCE = datetime(2026, 9, 1, tzinfo=timezone.utc)


class TestTaxonomyVersionStampAndLegacyGuard:

    @staticmethod
    def _forbid_taxonomy_reads(monkeypatch):
        from services.dual_translation import grader_cascade

        def _boom(db):
            raise AssertionError('taxonomy must not be read with the flag off')

        monkeypatch.setattr(grader_cascade, 'get_active_taxonomy', _boom)
        monkeypatch.setattr(grader_cascade, 'get_active_taxonomy_version', _boom)

    def test_flag_off_upsert_is_unchanged(self, monkeypatch):
        from scripts import dt_nightly_synthesis as mod

        monkeypatch.setattr(mod.Config, 'DT_TAXONOMY_COLUMNS', False)
        self._forbid_taxonomy_reads(monkeypatch)
        db = _FakeDB({})
        rows = [_profile_row()]

        mod.upsert_profile_rows(db, rows)

        assert db.calls == [('upsert', 'dt_error_profile_entry', [_profile_row()])]
        assert rows == [_profile_row()]

    def test_flag_off_records_unchanged_and_no_guard(self, monkeypatch, caplog):
        from scripts import dt_nightly_synthesis as mod

        monkeypatch.setattr(mod.Config, 'DT_TAXONOMY_COLUMNS', False)
        self._forbid_taxonomy_reads(monkeypatch)
        db = _FakeDB(_synthesis_tables('word_choice', 'particle_wa_ga'))

        with caplog.at_level('WARNING', logger='dt_nightly_synthesis'):
            records = mod.fetch_error_records(db, since=_SINCE)

        assert [r['subtype'] for r in records] == ['word_choice', 'particle_wa_ga']
        assert caplog.records == []

    def test_flag_on_stamps_every_upserted_row_without_mutating_input(self, monkeypatch):
        from scripts import dt_nightly_synthesis as mod
        from services.dual_translation import grader_cascade

        monkeypatch.setattr(mod.Config, 'DT_TAXONOMY_COLUMNS', True)
        monkeypatch.setattr(grader_cascade, 'get_active_taxonomy_version', lambda db: 6)
        db = _FakeDB({})
        rows = [_profile_row('word_choice'), _profile_row('measure_word')]

        mod.upsert_profile_rows(db, rows)

        (_, _, payload), = db.calls
        assert [r['taxonomy_version'] for r in payload] == [6, 6]
        assert all('taxonomy_version' not in r for r in rows)

    def test_flag_on_v5_active_stamps_5(self, monkeypatch):
        """Under v5 active the only change is the stamp."""
        from scripts import dt_nightly_synthesis as mod
        from services.dual_translation import grader_cascade

        monkeypatch.setattr(mod.Config, 'DT_TAXONOMY_COLUMNS', True)
        monkeypatch.setattr(grader_cascade, 'get_active_taxonomy_version', lambda db: 5)
        db = _FakeDB({})

        mod.upsert_profile_rows(db, [_profile_row()])

        (_, _, payload), = db.calls
        assert payload == [{**_profile_row(), 'taxonomy_version': 5}]

    def test_flag_on_unreadable_version_writes_unstamped(self, monkeypatch):
        """Never overwrite a stamped row with NULL on a transient read failure."""
        from scripts import dt_nightly_synthesis as mod
        from services.dual_translation import grader_cascade

        monkeypatch.setattr(mod.Config, 'DT_TAXONOMY_COLUMNS', True)
        monkeypatch.setattr(grader_cascade, 'get_active_taxonomy_version', lambda db: None)
        db = _FakeDB({})

        mod.upsert_profile_rows(db, [_profile_row()])

        assert db.calls == [('upsert', 'dt_error_profile_entry', [_profile_row()])]

    def test_flag_on_legacy_slug_warns_once_and_still_clusters(self, monkeypatch, caplog):
        from scripts import dt_nightly_synthesis as mod
        from services.dual_translation import grader_cascade

        monkeypatch.setattr(mod.Config, 'DT_TAXONOMY_COLUMNS', True)
        monkeypatch.setattr(grader_cascade, 'get_active_taxonomy', lambda db: _V6_TAXONOMY)
        monkeypatch.setattr(grader_cascade, 'get_active_taxonomy_version', lambda db: 6)
        db = _FakeDB(_synthesis_tables(
            'word_choice', 'particle_wa_ga', 'particle_wa_ga', 'script_choice',
        ))

        with caplog.at_level('WARNING', logger='dt_nightly_synthesis'):
            records = mod.fetch_error_records(db, since=_SINCE)

        # No silent drop: every row is still a synthesis record.
        assert [r['subtype'] for r in records] == [
            'word_choice', 'particle_wa_ga', 'particle_wa_ga', 'script_choice',
        ]
        warnings = [r for r in caplog.records if r.levelname == 'WARNING']
        assert len(warnings) == 1
        msg = warnings[0].getMessage()
        assert '3 error rows' in msg
        assert 'particle_wa_ga=2' in msg and 'script_choice=1' in msg
        assert 'word_choice' not in msg.split('slugs=')[1]

    def test_flag_on_all_active_slugs_is_silent(self, monkeypatch, caplog):
        """Negative case: in-vocabulary rows (from per-pair AND baseline lists) never warn."""
        from scripts import dt_nightly_synthesis as mod
        from services.dual_translation import grader_cascade

        monkeypatch.setattr(mod.Config, 'DT_TAXONOMY_COLUMNS', True)
        monkeypatch.setattr(grader_cascade, 'get_active_taxonomy', lambda db: _V6_TAXONOMY)
        db = _FakeDB(_synthesis_tables('word_choice', 'measure_word', 'particle_choice'))

        with caplog.at_level('WARNING', logger='dt_nightly_synthesis'):
            records = mod.fetch_error_records(db, since=_SINCE)

        assert len(records) == 3
        assert caplog.records == []

    def test_flag_on_unreadable_taxonomy_skips_guard_without_failing(self, monkeypatch, caplog):
        from scripts import dt_nightly_synthesis as mod
        from services.dual_translation import grader_cascade

        def _missing(db):
            raise RuntimeError('No active dt_taxonomy_version row')

        monkeypatch.setattr(mod.Config, 'DT_TAXONOMY_COLUMNS', True)
        monkeypatch.setattr(grader_cascade, 'get_active_taxonomy', _missing)
        db = _FakeDB(_synthesis_tables('particle_wa_ga'))

        with caplog.at_level('WARNING', logger='dt_nightly_synthesis'):
            records = mod.fetch_error_records(db, since=_SINCE)

        assert len(records) == 1
        assert any('legacy-slug check skipped' in r.getMessage() for r in caplog.records)


class TestAdvisoryLockKey:

    def _keys_in(self, filename):
        sql = (REPO_ROOT / 'migrations' / filename).read_text(encoding='utf-8')
        return set(re.findall(r'pg_(?:try_)?advisory_(?:un)?lock\((\d+)::bigint\)', sql))

    def test_dt_key_is_distinct_from_the_other_nightly_jobs(self):
        """A shared key would make two unrelated sweeps block each other — the
        DT job would silently never run on a night IRT ran long."""
        dt_keys = self._keys_in('dt_synthesis_advisory_lock.sql')
        assert dt_keys == {'1146377081'}
        assert dt_keys.isdisjoint(self._keys_in('study_plan_advisory_lock.sql'))
        assert '8901234567890123' not in dt_keys  # the IRT calibrator's key

    def test_lock_and_unlock_use_the_same_key(self):
        sql = (REPO_ROOT / 'migrations' / 'dt_synthesis_advisory_lock.sql').read_text(
            encoding='utf-8'
        )
        assert 'pg_try_advisory_lock(1146377081::bigint)' in sql
        assert 'pg_advisory_unlock(1146377081::bigint)' in sql
