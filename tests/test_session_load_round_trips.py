"""How many database calls loading a session makes, and how many of them wait
for each other ([[evaluations/latency-2026-12-26]]).

Every call to the fake takes ``LATENCY`` seconds, as a round trip does, so the
overlap of the recorded intervals shows what the code runs side by side.
``rounds`` is the longest run of calls that each started after the previous one
ended: page time is about ``rounds`` x the round trip. The limits are the
measured numbers; a change that raises one makes every load slower, so batch
the new read or run it beside the others (services.concurrency.run_parallel).
"""

import threading
import time
from collections import Counter
from types import SimpleNamespace

import pytest
from flask import Flask

from services import day_boundary, intro_drill, test_service, user_settings_cache
from services.practice import new_word_admission
from services.practice_session_service import PracticeSessionService
from services.study_session import session as study_session
from services.vocabulary_ladder import definition_serving
from tests.exercise_content_fakes import seed_content_files

LATENCY = 0.05
ZH, EN = 1, 2
USER = 'u1'


def _value(row, column):
    for part in column.split('.'):
        if not isinstance(row, dict) or part not in row:
            return _value
        row = row[part]
    return row


class _Query:
    """PostgREST-like builder; filters on a column the rows do not have match."""

    def __init__(self, db, table):
        self.db, self.table, self.tests, self.op, self.n = db, table, [], 'select', None

    def _where(self, column, test):
        self.tests.append(lambda r: _value(r, column) is _value or test(_value(r, column)))
        return self

    def eq(self, column, value):
        return self._where(column, lambda v: v == value)

    def in_(self, column, values):
        values = set(values)
        self.db.max_ids = max(self.db.max_ids, len(values))
        return self._where(column, lambda v: v in values)

    def limit(self, n):
        self.n = n
        return self

    def insert(self, rows):
        self.op, self.payload = 'insert', rows if isinstance(rows, list) else [rows]
        return self

    def update(self, values):
        self.op, self.payload = 'update', values
        return self

    @property
    def not_(self):
        return self

    def __getattr__(self, name):
        if name in ('select', 'lte', 'gte', 'gt', 'order', 'or_', 'is_', 'filter', 'single'):
            return lambda *a, **k: self
        raise AttributeError(name)

    def execute(self):
        with self.db.call(self.table if self.op == 'select' else f'{self.op} {self.table}'):
            rows = self.db.tables.setdefault(self.table, [])
            if self.op == 'insert':
                rows.extend(dict(r) for r in self.payload)
                return SimpleNamespace(data=self.payload, count=None)
            hit = [r for r in rows if all(t(r) for t in self.tests)]
            if self.op == 'update':
                for r in hit:
                    r.update(self.payload)
            return SimpleNamespace(data=[dict(r) for r in hit[:self.n]], count=len(hit))


class _Db:
    def __init__(self, tables, rpcs):
        self.tables, self.rpcs = tables, rpcs
        self.calls, self.max_ids, self.lock = [], 0, threading.Lock()

    def call(self, name):
        db = self

        class _Timed:
            def __enter__(self):
                self.start = time.monotonic()
                time.sleep(LATENCY)

            def __exit__(self, *_exc):
                with db.lock:
                    db.calls.append((self.start, time.monotonic(), name))
        return _Timed()

    def table(self, name):
        return _Query(self, name)

    def rpc(self, name, params):
        def execute():
            with self.call(name):
                return SimpleNamespace(data=self.rpcs[name](params))
        return SimpleNamespace(execute=execute)

    @property
    def names(self):
        return Counter(name for _, _, name in self.calls)

    @property
    def rounds(self):
        n, free_at = 0, 0.0
        for start, end, _ in sorted(self.calls, key=lambda c: c[1]):
            if start >= free_at:
                n, free_at = n + 1, end
        return n


def _day(n_words=40, n_evidence=450, unstarted=0, n_items=12):
    """A Chinese learner on the first load of a day: placement misses to teach,
    many knowledge rows, no session built yet."""
    senses = list(range(1000, 1000 + n_words))
    load = {'id': 'load', 'user_id': USER, 'language_id': ZH, 'load_date': '2026-12-26',
            'test_ids': [{'test_id': 't1', 'test_type': 'reading', 'slot_type': 'new'}],
            'completed_test_ids': [], 'completed_blocks': [],
            'daily_session_targets': {'practice_minutes': 12, 'flashcards': 1,
                                      'new_words_in_budget': 3}}
    tables = {
        'user_study_plans': [{'user_id': USER, 'language_id': ZH, 'timezone': 'UTC',
                              'new_words_per_day': 5, 'weekday_shape': [1.0] * 7,
                              'excluded_modules': []}],
        'daily_test_loads': [],
        'tests': [{'id': 't1', 'slug': 't1', 'title': 'T', 'language_id': ZH}],
        'users': [{'id': USER, 'native_language_id': EN, 'exercise_preferences': {}}],
        'user_word_ladder': [{
            'user_id': USER, 'sense_id': 5000 + i, 'word_state': 'active',
            'dim_word_senses': {'dim_vocabulary': {'language_id': ZH}}} for i in range(8)],
        'dim_word_senses': [{
            'id': s + shift, 'vocab_id': s, 'sense_rank': 1, 'definition_level': 'standard',
            'definition': f'meaning {s}', 'definition_language_id': lang,
            'example_sentence': None,
            'dim_vocabulary': {'lemma': f'词{s}', 'language_id': ZH, 'frequency_rank': 4.0,
                               'part_of_speech': 'noun', 'semantic_class': None}}
            for s in senses for shift, lang in ((0, ZH), (10_000, EN))],
        'user_vocabulary_knowledge': [{
            'user_id': USER, 'sense_id': 9000 + i, 'p_known': 0.2, 'evidence_count': 3,
            'word_test_correct': 0, 'word_test_wrong': 2, 'comprehension_wrong': 0,
            'status': 'learning', 'last_evidence_at': ''} for i in range(n_evidence)],
        'calibration_responses': [{
            'id': s, 'anchor_sense_id': s, 'anchor_vocab_id': s, 'item_kind': 'meaning',
            'is_correct': False, 'answered_at': '2999-01-01T00:00:00+00:00',
            'session_id': 'p', 'pair_response_id': None,
            'calibration_sessions': {'mode': 'placement', 'bkt_applied_at': 'x'}}
            for s in senses],
    }

    def state(_params):
        return {'governor': {'level': 'normal'}, 'ladder': {
            'unstarted': unstarted + sum(1 for r in tables['user_word_ladder']
                                         if r.get('word_state') == 'intro'),
            'started_today': 0, 'unstarted_sense_ids': []}}

    items = seed_content_files([
        {'exercise_id': f'e{s}', 'sense_id': s, 'mode': 'maintenance', 'expected_seconds': 45,
         'exercise_type': 'definition_match'} for s in senses[-n_items:]], ZH)
    rpcs = {
        'build_daily_session': lambda _p: tables['daily_test_loads'].append(load) or {'ok': True},
        'new_word_state_inputs': state,
        'set_new_words_shortfall': lambda _p: True,
        'prestudy_plan_inputs': lambda _p: {},
        'get_practice_session': lambda p: {
            'items': [dict(i) for i in items] if p['p_mode'] == 'maintenance' else [],
            'no_content_reason': None},
    }
    return _Db(tables, rpcs)


@pytest.fixture(autouse=True)
def cold(monkeypatch):
    """A fresh process: nothing cached. The gloss pools are loaded, as the
    worker does at start (web/preload.py)."""
    for cache in (user_settings_cache.forget, new_word_admission.forget_empty_intake):
        cache(USER)
    monkeypatch.setattr(day_boundary, 'local_date',
                        lambda *_a, **_k: day_boundary.date(2026, 12, 26))
    monkeypatch.setattr(new_word_admission, 'local_date',
                        lambda *_a, **_k: day_boundary.date(2026, 12, 26))
    pool = definition_serving.GlossPool(language_id=ZH, gloss_language_id=EN)
    monkeypatch.setattr(definition_serving, 'get_pool', lambda *_a, **_k: pool)
    monkeypatch.setattr(definition_serving, 'warm', lambda *_a, **_k: None)
    monkeypatch.setattr(definition_serving, 'apply', lambda *_a, **_k: 0)
    import services.vocabulary_ladder.speed_round as speed_round
    monkeypatch.setattr(speed_round, 'get_speed_round_composer', lambda: SimpleNamespace(
        has_enough_mastered=lambda u, lang: False))
    from services.dual_translation.repair import service as repair
    monkeypatch.setattr(repair, 'count_due', lambda *a, **k: 0)
    monkeypatch.setattr(study_session, 'due_card_count', lambda db, u, lang: _count(db))
    yield
    user_settings_cache.forget(USER)


def _count(db):
    with db.call('user_flashcards'):
        return 3


def load_day(db):
    svc = PracticeSessionService(db)
    with Flask(__name__).test_request_context('/', method='GET'):
        today = day_boundary.plan_today_iso(db, USER, ZH)
        return study_session.build_study_session(
            db, USER, ZH, today, test_service=test_service.TestService(supabase_admin=db),
            practice_service=svc, mpnw=lambda: 3.0)


def load_practice(db, mode='acquisition', minutes=10):
    with Flask(__name__).test_request_context('/', method='GET'):
        return PracticeSessionService(db).get_session(USER, ZH, mode=mode, target_minutes=minutes)


def test_first_load_of_a_day():
    db = _day()
    payload = load_day(db)
    assert payload['queue'] and payload['word_stats']
    ladder = [r['sense_id'] for r in db.tables['user_word_ladder'] if r['word_state'] == 'intro']
    assert len(ladder) == 5                       # the day's words were admitted
    # Their missing exercises are asked for in one call per kind of word, not one per word.
    assert len(db.tables['generation_queue']) == 10
    assert db.names['generation_queue'] == db.names['insert generation_queue'] == 2
    # One read each of what every step uses; the state again after admission.
    assert db.names['user_study_plans'] == 1
    assert db.names['new_word_state_inputs'] == 2
    assert db.rounds <= 15                        # one of them leaves out quarantined words
    assert sum(db.names.values()) <= 34


def test_a_repeat_load_reads_each_thing_once():
    db = _day(unstarted=5)                       # today's words are already admitted
    load_day(db)
    db.calls.clear()
    load_day(db)
    assert max(db.names.values()) == 1
    assert db.rounds <= 4
    assert sum(db.names.values()) <= 9


def test_practice_block_with_untaught_words():
    db = _day(unstarted=5)
    db.tables['calibration_responses'] = []
    payload = load_practice(db)
    assert payload['intro_drill']['words']        # met once, never taught: drilled first
    assert db.rounds <= 14                        # one of them checks which words are already known
    assert sum(db.names.values()) <= 28


def test_a_long_block_asks_for_the_floor_only_when_short():
    db = _day(unstarted=5, n_items=0)
    load_practice(db, mode='acquisition', minutes=60)
    assert db.names['get_practice_session'] == 2  # one after the other: it may not be needed
    calls = [c for c in db.calls if c[2] == 'get_practice_session']
    assert calls[1][0] >= calls[0][1]


def test_intro_words_are_filtered_by_language_in_one_read():
    db = _day()
    db.tables['user_word_ladder'] = [
        {'user_id': USER, 'sense_id': n, 'word_state': 'intro', 'intro_stage': 2,
         'intro_due_date': '2026-12-26', 'intro_history': [],
         'dim_word_senses': {'dim_vocabulary': {'language_id': lang}}}
        for n, lang in ((1, ZH), (2, 3))]
    rows = intro_drill.due_rows(db, USER, ZH, day_boundary.date(2026, 12, 26))
    assert [r['sense_id'] for r in rows] == [1] and 'dim_word_senses' not in rows[0]
    assert len(db.calls) == 1
