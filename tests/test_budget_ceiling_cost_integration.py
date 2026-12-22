"""Budget ceiling, exercised end-to-end from a mocked LLM response.

tests/test_generation_batch_workers.py already pins the ceiling-abort
arithmetic in run_chunk, but it does so by monkeypatching
``run_generation_batch.spend_since`` directly — it never proves that a real
LLM response carrying a cost actually turns into a row ``spend_since`` can
read. This file closes that gap: it mocks only the OpenRouter HTTP call (via
services.llm_service's client pool), lets the REAL call_llm -> _log_llm_call
-> spend_since chain run unmocked, and checks the ceiling still trips.

Why this matters (TASK-515 support, restated): the whole point of Phase 0 is
that a budget ceiling is only as trustworthy as the column it reads. A test
that mocks spend_since proves the arithmetic; this one proves the wiring in
front of it — that a dollar OpenRouter reports is a dollar spend_since counts.
"""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone

import pytest

import services.llm_service as svc
from scripts import run_generation_batch as batch
from tests.exercise_content_fakes import FakeContentDB


# ---------------------------------------------------------------------------
# A fake Supabase-like DB whose 'llm_calls' table is a real, queryable list —
# writes from _log_llm_call land in the same store spend_since() reads from.
# ---------------------------------------------------------------------------

class _Resp:
    def __init__(self, data):
        self.data = data


class _LLMCallsTable:
    """Serves both the insert side (_log_llm_call) and the select side
    (spend_since / _judge_verdicts_since) against one shared row list."""

    def __init__(self, rows: list, on_cost_read=None):
        self._rows = rows
        self._on_cost_read = on_cost_read
        self._pending_insert = None
        self._since = None
        self._not_null_col = None
        self._range = (0, 999)
        self.not_ = self

    def insert(self, row):
        self._pending_insert = dict(row)
        return self

    def select(self, *_a, **_k):
        return self

    def gte(self, _col, since_iso):
        self._since = since_iso
        return self

    def is_(self, col, _val):
        self._not_null_col = col
        return self

    def order(self, *_a, **_k):
        return self

    def range(self, start, end):
        self._range = (start, min(end, start + 999))   # PostgREST's 1000-row cap
        return self

    def execute(self):
        if self._pending_insert is not None:
            row = self._pending_insert
            row.setdefault('created_at', datetime.now(timezone.utc).isoformat())
            self._rows.append(row)
            self._pending_insert = None
            return _Resp([row])

        rows = self._rows
        if self._since is not None:
            rows = [r for r in rows if r.get('created_at', '') >= self._since]
        if self._not_null_col is not None:
            rows = [r for r in rows if r.get(self._not_null_col) is not None]
        if self._not_null_col == 'cost_usd' and self._on_cost_read is not None:
            self._on_cost_read()   # spend_since() is reading the spend
        start, end = self._range
        return _Resp(list(rows[start:end + 1]))


class _CombinedDB(FakeContentDB):
    """Routes 'llm_calls' to a real queryable store; the exercise rows go through
    the real ``store.write_sense`` (ADR-049) into the ``FakeContentDB`` table and
    RPCs — exactly what run_chunk touches for a scripted-success sense.
    """

    def __init__(self):
        super().__init__()
        self.llm_calls_rows: list = []
        # Set the first time spend_since() reads llm_calls.
        self.spend_read = threading.Event()

    def table(self, name):
        if name == 'llm_calls':
            return _LLMCallsTable(self.llm_calls_rows, self.spend_read.set)
        return super().table(name)


# ---------------------------------------------------------------------------
# A minimal fake OpenRouter client — the only thing actually mocked
# ---------------------------------------------------------------------------

class _Message:
    def __init__(self, content):
        self.content = content


class _Choice:
    def __init__(self, content):
        self.message = _Message(content)


class _Usage:
    def __init__(self, cost):
        self.cost = cost
        self.model_extra = {}


class _Response:
    def __init__(self, content, cost):
        self.choices = [_Choice(content)]
        self.usage = _Usage(cost)
        self.model = None


class _Completions:
    def __init__(self, cost_per_call: float):
        self._cost_per_call = cost_per_call

    def create(self, **_payload):
        return _Response('{"ok": true}', self._cost_per_call)


class _Chat:
    def __init__(self, cost_per_call: float):
        self.completions = _Completions(cost_per_call)


class _FakeOpenRouterClient:
    """base_url deliberately contains 'openrouter' — this is what
    ``_is_openrouter`` keys off to request usage accounting at all."""

    def __init__(self, cost_per_call: float):
        self.base_url = 'https://openrouter.ai/api/v1'
        self.chat = _Chat(cost_per_call)


# ---------------------------------------------------------------------------
# A pipeline whose "generation" is one real call_llm() call per sense —
# exercising the actual cost-logging path, not a scripted status dict.
# ---------------------------------------------------------------------------

class _CostLoggingPipeline:
    """generate_for_sense places one real (mocked-transport) call_llm() call
    per sense, at a fixed cost, then reports success — so run_chunk's ceiling
    check is fed by genuine llm_calls rows rather than a stubbed number."""

    cost_per_call: float = 0.50
    # When set, senses after this one wait until spend_since() has read the
    # spend, i.e. until run_chunk's first ceiling check has run.
    hold_after: int | None = None

    def __init__(self, db=None):
        self._db = db

    def generate_for_sense(self, sense_id, language_id):
        if self.hold_after is not None and sense_id > self.hold_after:
            assert self._db.spend_read.wait(timeout=30), 'the ceiling check never ran'
        svc.call_llm(
            f'generate sense {sense_id}',
            model='google/gemini-3.5-flash-lite',
            response_format='json_object',
            provider='openrouter',
            pipeline='vocab_ladder',
            task_name='vocab_prompt1_core',
            sense_id=sense_id,
        )
        return {'status': 'success', 'errors': []}


class _NoOpRenderer:
    def __init__(self, _db=None):
        self.last_skips: list = []

    def build_rows(self, sense_id, _language_id):
        return [{'id': str(uuid.uuid4()), 'word_sense_id': sense_id, 'language_id': 1,
                 'exercise_type': 'cloze_completion', 'source_type': 'vocabulary',
                 'content': {'sentence': f's{sense_id}'}}]


def _senses(n: int) -> list[dict]:
    return [{'sense_id': i, 'lemma': f'word{i}'} for i in range(1, n + 1)]


@pytest.fixture
def _wire_real_cost_path(monkeypatch):
    """Point run_chunk's late imports at the cost-logging fakes, patch the LLM
    transport, and route llm_service's observability writes at the SAME
    _CombinedDB instance run_chunk itself queries via spend_since — that
    shared instance is what makes this an integration test rather than two
    independently-mocked halves.
    """
    import services.vocabulary_ladder.asset_pipeline as ap
    import services.vocabulary_ladder.exercise_renderer as er
    import services.vocabulary_ladder.queue_drain as qd

    db = _CombinedDB()
    fake_client = _FakeOpenRouterClient(_CostLoggingPipeline.cost_per_call)

    monkeypatch.setattr(ap, 'VocabAssetPipeline', _CostLoggingPipeline)
    monkeypatch.setattr(er, 'LadderExerciseRenderer', _NoOpRenderer)
    monkeypatch.setattr(qd, 'enqueue', lambda *a, **k: True)
    monkeypatch.setattr(svc, 'get_client', lambda *a, **kw: fake_client)
    monkeypatch.setattr(
        'services.supabase_factory.get_supabase_admin', lambda: db,
    )
    # Deliberately NOT monkeypatching batch.spend_since or
    # batch._judge_verdicts_since — those must run for real against `db`.
    return db


def test_real_llm_cost_reaches_spend_since_and_trips_the_ceiling(_wire_real_cost_path, monkeypatch):
    db = _wire_real_cost_path

    # 20 senses x $0.50/call = $10 actual spend; a $1 ceiling must abort well
    # before the chunk finishes. The check runs on the main thread after every
    # 10th completion, so with nothing holding it back the worker can finish
    # all 20 before the first check (H-08). Holding senses 11+ until the check
    # has read the spend makes the abort land after sense 10 or 11.
    monkeypatch.setattr(_CostLoggingPipeline, 'hold_after', 10)
    report = batch.run_chunk(db, 1, _senses(20), 1.00, False, workers=1)

    assert report.aborted_reason is not None
    assert 'exceeds ceiling' in report.aborted_reason
    # The abort must have fired before all 20 were attempted.
    assert report.succeeded < 20
    # And the cost it read must be real, not a stub — every $0.50 sense that
    # got to run should show up in spend_since's own accounting.
    assert report.cost_usd >= 0.50 * report.succeeded


def test_llm_calls_rows_actually_carry_the_reported_cost(_wire_real_cost_path):
    """Sanity check on the fixture itself: prove the rows landed with
    cost_usd set, independent of the ceiling logic."""
    db = _wire_real_cost_path

    batch.run_chunk(db, 1, _senses(3), None, False, workers=1)

    assert len(db.llm_calls_rows) == 3
    for row in db.llm_calls_rows:
        assert row['cost_usd'] == pytest.approx(0.50)
        assert row['pipeline'] == 'vocab_ladder'


def test_ceiling_is_not_tripped_when_spend_stays_under_it(_wire_real_cost_path):
    db = _wire_real_cost_path

    # 12 senses x $0.50 = $6, but a $100 ceiling should never fire.
    report = batch.run_chunk(db, 1, _senses(12), 100.00, False, workers=1)

    assert report.aborted_reason is None
    assert report.succeeded == 12
    assert len({r['word_sense_id'] for r in db.rows()}) == 12


# ---------------------------------------------------------------------------
# spend_since itself: sums cost_usd, filters by time, ignores NULLs
# ---------------------------------------------------------------------------

def test_spend_since_sums_only_rows_with_a_cost_and_since_the_cutoff():
    db = _CombinedDB()
    db.llm_calls_rows.extend([
        {'cost_usd': 0.10, 'created_at': '2026-01-01T00:00:00+00:00'},
        {'cost_usd': 0.20, 'created_at': '2026-01-02T00:00:00+00:00'},
        {'cost_usd': None, 'created_at': '2026-01-02T00:00:01+00:00'},  # NULL cost, excluded
        {'cost_usd': 0.30, 'created_at': '2025-12-31T00:00:00+00:00'},  # before cutoff, excluded
    ])

    spent = batch.spend_since(db, '2026-01-01T00:00:00+00:00')

    assert spent == pytest.approx(0.30)  # only the two rows from 2026-01-01 onward with non-null cost


def test_spend_since_counts_every_row_past_the_1000_row_response_cap():
    """A sum over one capped response would leave the ceiling unreachable."""
    db = _CombinedDB()
    db.llm_calls_rows.extend(
        {'cost_usd': 0.01, 'created_at': '2026-01-01T00:00:00+00:00'} for _ in range(2500))

    assert batch.spend_since(db, '2026-01-01T00:00:00+00:00') == pytest.approx(25.0)


# ---------------------------------------------------------------------------
# A spend that cannot be read is unknown, not $0 (owner, 2026-12-22)
# ---------------------------------------------------------------------------

def _break_cost_reads(db, monkeypatch, failures=None):
    """Make reading the spend fail: every time, or only the first ``failures`` times."""
    seen = []

    def fail():
        seen.append(1)
        db.spend_read.set()
        if failures is None or len(seen) <= failures:
            raise RuntimeError('statement timeout')

    real_table = db.table
    monkeypatch.setattr(db, 'table', lambda name: (
        _LLMCallsTable(db.llm_calls_rows, fail) if name == 'llm_calls' else real_table(name)))


@pytest.mark.parametrize('failures', [None, 1])
def test_a_failed_spend_read_stops_a_run_with_a_ceiling(_wire_real_cost_path, monkeypatch, failures):
    db = _wire_real_cost_path
    _break_cost_reads(db, monkeypatch, failures)
    monkeypatch.setattr(_CostLoggingPipeline, 'hold_after', 10)

    report = batch.run_chunk(db, 1, _senses(20), 100.00, False, workers=1)

    assert 'could not read the spend' in report.aborted_reason
    assert report.spend_unknown
    assert report.succeeded < 20
    batch._print_report(report)


def test_a_chunk_too_short_for_a_mid_run_check_still_stops_the_run(_wire_real_cost_path, monkeypatch):
    db = _wire_real_cost_path
    _break_cost_reads(db, monkeypatch)

    report = batch.run_chunk(db, 1, _senses(3), 100.00, False, workers=1)

    assert report.spend_unknown and report.aborted_reason
    assert report.cost_usd is None


def test_a_failed_spend_read_without_a_ceiling_does_not_stop_the_run(_wire_real_cost_path, monkeypatch):
    db = _wire_real_cost_path
    _break_cost_reads(db, monkeypatch)

    report = batch.run_chunk(db, 1, _senses(12), None, False, workers=1)

    assert report.aborted_reason is None and report.succeeded == 12
    assert report.cost_usd is None
    batch._print_report(report)


@pytest.mark.parametrize('spend_unknown, languages', [(True, [1]), (False, [1, 2, 3])])
def test_an_unreadable_spend_stops_the_remaining_languages(monkeypatch, spend_unknown, languages):
    ran = []

    def fake_run_language(_db, language_id, *_a, **_k):
        ran.append(language_id)
        return [batch.ChunkReport(language_id=language_id, cost_usd=None,
                                  aborted_reason='x', spend_unknown=spend_unknown)]

    monkeypatch.setattr(batch, 'admin_db', lambda: None)
    monkeypatch.setattr(batch, 'run_language', fake_run_language)
    monkeypatch.setattr('sys.argv', ['x', '--all-languages', '--ceiling', '5'])

    with pytest.raises(SystemExit) as exc:
        batch.main()

    assert exc.value.code == 2
    assert ran == languages
