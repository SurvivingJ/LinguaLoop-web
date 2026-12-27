"""New-word drill (services/intro_drill.py, ADR-040).

The engine fixture tests/fixtures/intro_drill/engine_cases.json is produced by
the client engine (static/js/session/players/intro_drill.js) and replayed by
tests/unit/intro-drill.test.js; here ``recount`` must reach the same verdict
on the same attempts, so client and server count the same way.
"""

import json
from datetime import date
from pathlib import Path

import pytest

from services import intro_drill as idr

CASES = json.loads((Path(__file__).parent / 'fixtures' / 'intro_drill' / 'engine_cases.json').read_text())


@pytest.mark.parametrize('case', CASES, ids=[c['name'] for c in CASES])
def test_recount_matches_client_engine(case):
    for r in case['results']:
        rc = idr.recount(r['stage'], r['attempts'], r['n_words'], r['formats'],
                         (r.get('shown') or {}).get('pos'))
        assert rc['passed'] == r['expect']['passed'], r['sense_id']
        assert rc['counted'] == r['expect']['counted'], r['sense_id']
        assert rc['target'] == r['expect']['target'], r['sense_id']


def _att(pos, fmt, ok=True, idk=False, gap=4):
    return {'pos': pos, 'format': fmt, 'correct': ok, 'idk': idk, 'gap': gap}


def test_recount_rules():
    # too soon: second right answer 2 items later does not count
    rc = idr.recount(1, [_att(0, 'def_mc'), _att(3, 'rev_mc')], 5, ['def_mc', 'rev_mc'])
    assert rc['counted'] == 1
    # same format twice in a row does not count
    rc = idr.recount(1, [_att(0, 'def_mc'), _att(5, 'def_mc')], 5, ['def_mc', 'rev_mc'])
    assert rc['counted'] == 1
    # idk never counts; cold miss raises target in stages 2-4
    rc = idr.recount(2, [_att(0, 'read_typed', False, True), _att(5, 'def_mc')], 5, ['read_typed', 'def_mc'])
    assert rc['target'] == 4 and rc['counted'] == 1 and rc['cold_correct'] is False
    # the claimed gap is clamped to 0..what the block size allows
    rc = idr.recount(1, [_att(0, 'def_mc', gap=99), _att(2, 'rev_mc', gap=99)], 2, ['def_mc', 'rev_mc'])
    assert rc['counted'] == 2        # 2 words: at most 1 item between repeats is required
    rc = idr.recount(1, [_att(0, 'def_mc', gap=99), _att(2, 'rev_mc', gap=99)], 6, ['def_mc', 'rev_mc'])
    assert rc['counted'] == 1        # 6 words: the gap is 4, one item between is too soon
    # attempts past the cap are ignored
    many = [_att(i * 5, 'def_mc' if i % 2 else 'rev_mc', ok=False) for i in range(20)]
    assert idr.recount(3, many, 5, ['def_mc', 'rev_mc'])['items'] == idr.INTRO_ITEM_CAPS[3]


def test_advance_schedule_and_graduation():
    today = date(2026, 11, 9)
    row = {'intro_history': [], 'family_confidence': {'form_recognition': 0.1}, 'family_success_dates': {}}
    up = idr.advance(row, 1, True, today, {'stage': 1, 'date': '2026-11-09', 'passed': True})
    assert up['intro_stage'] == 2 and up['intro_due_date'] == '2026-11-10'
    up = idr.advance(row, 3, True, today, {'stage': 3})
    assert up['intro_stage'] == 4 and up['intro_due_date'] == '2026-11-11'
    up = idr.advance(row, 2, False, today, {'stage': 2})
    assert 'intro_stage' not in up and up['intro_due_date'] == '2026-11-10'
    hist = [{'stage': s, 'date': d, 'passed': True} for s, d in ((1, '2026-11-05'), (2, '2026-11-06'), (3, '2026-11-07'))]
    up = idr.advance({**row, 'intro_history': hist}, 4, True, today, {'stage': 4, 'date': '2026-11-09', 'passed': True})
    assert up['word_state'] == 'active' and up['current_ring'] == 2 and up['intro_stage'] is None
    assert up['family_confidence']['form_recognition'] == idr.INTRO_GRADUATE_FORM_RECOGNITION
    assert up['family_success_dates']['form_recognition'] == ['2026-11-07', '2026-11-09']


def test_select_block_rows_quota_and_modes():
    rows = [
        {'sense_id': 1, 'intro_stage': 2, 'intro_history': [{'stage': 1}], 'created_at': 'a'},
        {'sense_id': 2, 'intro_stage': 1, 'intro_history': [], 'created_at': 'b'},
        {'sense_id': 3, 'intro_stage': 1, 'intro_history': [{'event': 'queued', 'source': 'prestudy'}], 'created_at': 'c'},
        {'sense_id': 4, 'intro_stage': 1, 'intro_history': [{'event': 'restart'}], 'created_at': 'd'},
    ]
    ids = lambda rs: [r['sense_id'] for r in rs]  # noqa: E731
    assert ids(idr.select_block_rows(rows, 'maintenance', 5)) == [1, 4]
    assert ids(idr.select_block_rows(rows, 'acquisition', 1)) == [1, 4, 3]   # prestudy-queued first
    assert ids(idr.select_block_rows(rows, 'auto', 5)) == [1, 4, 3, 2]
    assert ids(idr.select_block_rows(rows, 'acquisition', 0)) == [1, 4]


def test_word_formats():
    assert idr.word_formats(1, 'ja', True, True, set()) == ['read_typed', 'def_mc', 'read_typed2', 'rev_mc', 'cloze_mc']
    f = idr.word_formats(2, 'ja', True, False, {'use'})
    assert f[0] == 'read_typed' and 'ex_use' in f and 'ex_judge' not in f
    f = idr.word_formats(1, 'en', False, False, set())
    assert 'read_typed' not in f and 'recall_typed' in f and len(f) >= 2
    assert idr.word_formats(4, 'ja', False, False, set())[0] == 'recall_typed'


# ---------------------------------------------------------------------------
# _reading (TASK-1082): zh readings without a "(numbered)" part
# ---------------------------------------------------------------------------

def test_reading_zh_diacritic_only_derives_the_numbered_form():
    assert idr._reading({'reading': 'yuán xíng'}, 'zh') == {'shown': 'yuán xíng', 'numbered': 'yuan2 xing2'}
    # the TASK-1074 SQL fixtures, space-separated (calibration_zh_normaliser_fix.sql)
    assert idr._reading({'reading': 'bēi zi'}, 'zh')['numbered'] == 'bei1 zi5'
    assert idr._reading({'reading': 'lǜ shī'}, 'zh')['numbered'] == 'lü4 shi1'
    assert idr._reading({'reading': 'nǚ ér'}, 'zh')['numbered'] == 'nü3 er2'
    assert idr._reading({'reading': 'ma'}, 'zh')['numbered'] == 'ma5'


def test_reading_zh_with_a_numbered_part_is_unchanged():
    assert idr._reading({'reading': 'mù tou (mu4 tou5)'}, 'zh') == {'shown': 'mù tou', 'numbered': 'mu4 tou5'}
    assert idr._reading({'reading': 'lǜ (lü4)'}, 'zh') == {'shown': 'lǜ', 'numbered': 'lü4'}


def test_reading_zh_that_is_not_pinyin_has_no_reading():
    assert idr._reading({'reading': '你好'}, 'zh') is None
    assert idr._reading({'reading': 'ok!'}, 'zh') is None
    assert idr._reading({'reading': ''}, 'zh') is None


def test_reading_ja_and_en_unchanged():
    assert idr._reading({'reading': 'すぴーど-speed'}, 'ja') == {'shown': 'すぴーど', 'numbered': None}
    assert idr._reading({'reading': 'たべる'}, 'ja') == {'shown': 'たべる', 'numbered': None}
    assert idr._reading({'reading': 'rʌn'}, 'en') is None


def test_word_formats_start_with_read_typed_for_a_diacritic_only_zh_word():
    rd = idr._reading({'reading': 'yuán xíng'}, 'zh')
    assert idr.word_formats(1, 'zh', rd is not None, False, set())[0] == 'read_typed'
    assert idr.word_formats(2, 'zh', rd is not None, False, set())[0] == 'read_typed'


# ---------------------------------------------------------------------------
# complete_word against a small in-memory DB
# ---------------------------------------------------------------------------

class _Q:
    def __init__(self, db, table):
        self.db, self.table, self.filters, self.op, self.payload = db, table, [], 'select', None

    def select(self, *_a, **_k):
        return self

    def eq(self, k, v):
        if '.' in k:                      # a column of an embedded table
            return self
        self.filters.append(lambda r: r.get(k) == v)
        return self

    def is_(self, _k, _v):               # quarantine filter on an embedded table
        return self

    def in_(self, k, vs):
        self.filters.append(lambda r: r.get(k) in vs)
        return self

    def lte(self, k, v):
        self.filters.append(lambda r: r.get(k) is not None and r.get(k) <= v)
        return self

    def limit(self, *_a):
        return self

    def insert(self, rows):
        self.op, self.payload = 'insert', rows if isinstance(rows, list) else [rows]
        return self

    def update(self, upd):
        self.op, self.payload = 'update', upd
        return self

    def execute(self):
        rows = self.db.tables.setdefault(self.table, [])
        if self.op == 'insert':
            rows.extend(dict(r) for r in self.payload)
            return type('R', (), {'data': self.payload})()
        hit = [r for r in rows if all(f(r) for f in self.filters)]
        if self.op == 'update':
            for r in hit:
                r.update(self.payload)
        return type('R', (), {'data': hit})()


class _Db:
    def __init__(self):
        self.tables = {}

    def table(self, name):
        return _Q(self, name)

    def rpc(self, name, params):
        assert name == 'intro_commit_word'
        rows = [r for r in self.tables.get('user_word_ladder', [])
                if r['user_id'] == params['p_user_id'] and r['sense_id'] == params['p_sense_id']]
        ok = bool(rows) and rows[0].get('word_state') == 'intro' and rows[0].get('intro_stage') == params['p_stage']
        if ok:
            self.tables.setdefault('exercise_attempts', []).extend(
                {**a, 'user_id': params['p_user_id'], 'sense_id': params['p_sense_id'], 'source': 'intro'}
                for a in params['p_attempts'])
            rows[0].update(params['p_update'])
        return type('R', (), {'execute': lambda self_: type('D', (), {'data': ok})()})()


@pytest.fixture
def db(monkeypatch):
    d = _Db()
    d.tables['user_word_ladder'] = [{
        'user_id': 'u', 'sense_id': 5, 'word_state': 'intro', 'intro_stage': 1,
        'intro_history': [], 'family_confidence': {}, 'family_success_dates': {}}]
    d.tables['dim_word_senses'] = [{'id': 5, 'dim_vocabulary': {'language_id': 3}}]
    monkeypatch.setattr(idr, '_today', lambda *_a: date(2026, 11, 9))
    monkeypatch.setattr(idr, '_request_generation_if_short', lambda *_a: None)
    import services.study_time as st
    monkeypatch.setattr(st, 'credit_study_time', lambda *a, **k: True)
    import services.vocabulary.knowledge_service as ks
    calls = []
    monkeypatch.setattr(ks.VocabularyKnowledgeService, '__init__', lambda self, _db: None)
    monkeypatch.setattr(ks.VocabularyKnowledgeService, 'update_from_word_tests_batch',
                        lambda self, **k: calls.append(k) or [])
    d.evidence = calls
    return d


def test_complete_word_advances_and_records(db):
    fmts = ['read_typed', 'def_mc', 'read_typed2', 'rev_mc', 'cloze_mc']
    atts = [_att(i * 5, f) for i, f in enumerate(fmts)]
    out = idr.complete_word(db, 'u', {'sense_id': 5, 'stage': 1, 'n_words': 6, 'formats': fmts, 'attempts': atts})
    assert out['ok'] and out['passed'] and out['next_stage'] == 2 and out['next_due'] == '2026-11-10'
    row = db.tables['user_word_ladder'][0]
    assert row['intro_stage'] == 2 and row['intro_history'][-1]['stage'] == 1
    ea = db.tables['exercise_attempts']
    assert len(ea) == 5 and all(r['source'] == 'intro' and r['exercise_id'] is None for r in ea)
    assert db.evidence[0]['results'] == [{'sense_id': 5, 'is_correct': True}]
    assert db.evidence[0]['side_effects'] is False
    # replay of the same stage is a no-op
    again = idr.complete_word(db, 'u', {'sense_id': 5, 'stage': 1, 'n_words': 6, 'formats': fmts, 'attempts': atts})
    assert again['ok'] is False and len(db.tables['exercise_attempts']) == 5


def test_complete_word_rejects_other_users_rows(db):
    out = idr.complete_word(db, 'someone-else', {'sense_id': 5, 'stage': 1, 'attempts': []})
    assert out['ok'] is False


def test_extra_minutes_per_day():
    assert idr.extra_minutes_per_day(0) == 0
    assert idr.extra_minutes_per_day(12) == 9   # 12 words x 17 items x 10 s / 4 days


def test_restart_if_demoted_only_for_drill_words(db):
    row = db.tables['user_word_ladder'][0]
    row.update({'word_state': 'active', 'intro_stage': None, 'current_ring': 1,
                'intro_history': [{'stage': 4, 'passed': True}],
                'family_success_dates': {'form_recognition': ['2026-11-01', '2026-11-03']}})
    assert idr.restart_if_demoted(db, 'u', 5, 3, {'demoted': True, 'current_ring': 1}) is True
    assert row['word_state'] == 'intro' and row['intro_stage'] == 1 and row['intro_due_date'] == '2026-11-10'
    assert row['family_success_dates']['form_recognition'] == []
    assert row['intro_history'][-1]['event'] == 'restart'
    # restart rows bypass the new-word quota
    assert idr.bypasses_quota(row)
    # a legacy word (never in the drill) keeps the ring-1 path
    row.update({'word_state': 'active', 'intro_stage': None, 'intro_history': []})
    assert idr.restart_if_demoted(db, 'u', 5, 3, {'demoted': True, 'current_ring': 1}) is False
    # no demotion, or a demotion that is not to ring 1: nothing happens
    row['intro_history'] = [{'stage': 4}]
    assert idr.restart_if_demoted(db, 'u', 5, 3, {'demoted': False}) is False
    assert idr.restart_if_demoted(db, 'u', 5, 3, {'demoted': True, 'current_ring': 2}) is False


def _intro_reviews(queue, targets, completed, n_intro=0, n_followups=0):
    """The intro-review step of the daily queue, with the two due counts given."""
    from services.study_session import queue as sq, session
    status = sq.intro_reviews_status(queue, targets, completed)
    reads = {'intro_due': (n_intro, None), 'followups_due': (n_followups, None)}
    return session.with_intro_reviews(queue, status, reads)


def test_intro_reviews_chunk_in_daily_queue():
    queue = [{'kind': 'test', 'id': 't1', 'is_completed': False},
             {'kind': 'practice', 'id': 'practice_acq_1', 'mode': 'acquisition', 'is_completed': False}]
    out = _intro_reviews(queue, {}, [], n_intro=6)
    assert [q['id'] for q in out] == ['t1', 'intro_reviews', 'practice_acq_1']
    assert out[1]['mode'] == 'maintenance' and out[1]['minutes'] == 4
    # an open maintenance chunk already carries them
    maint = queue + [{'kind': 'practice', 'id': 'practice_maint_1', 'mode': 'maintenance', 'is_completed': False}]
    assert _intro_reviews(maint, {}, [], n_intro=6) == maint
    # vocabulary review excluded: never added
    assert _intro_reviews(queue, {'excluded_modules': ['practice']}, [], n_intro=6) == queue
    # done today: stays as a completed item
    done = _intro_reviews(queue, {}, ['intro_reviews'], n_intro=6)
    assert done[1]['is_completed'] is True
    # a failed count leaves the queue as it was
    from services.study_session import session
    failed = {'intro_due': (None, RuntimeError('db down')), 'followups_due': (0, None)}
    assert session.with_intro_reviews(queue, 'check', failed) == queue


def test_review_chunk_added_for_due_prestudy_followups_alone():
    # A learner with no study plan row has no practice chunks; due prestudy
    # next-day reviews still get a slot so Practice mode shows them.
    queue = [{'kind': 'test', 'id': 't1', 'is_completed': True}]
    out = _intro_reviews(queue, {}, [], n_followups=3)
    assert [q['id'] for q in out] == ['t1', 'intro_reviews']
    assert out[1]['mode'] == 'maintenance' and out[1]['minutes'] == 2   # 3 x 30 s
    assert _intro_reviews(queue, {}, []) == queue


def test_daily_session_counts_due_reviews_for_the_learners_local_day(monkeypatch):
    """GET /api/study-session reads both due counts for the resolved local day
    and adds the chunk from them."""
    from types import SimpleNamespace
    from flask import Flask
    from services.study_session import session
    seen = {}

    def intro_due(db, user_id, language_id, today):
        seen['intro'] = (user_id, language_id, today)
        return 6

    def followups_due(db, user_id, language_id, today):
        seen['followups'] = (user_id, language_id, today)
        return 0

    monkeypatch.setattr(idr, 'due_review_count', intro_due)
    monkeypatch.setattr(session, 'due_followup_count', followups_due)
    import services.vocabulary_ladder.speed_round as sr
    monkeypatch.setattr(sr, 'get_speed_round_composer',
                        lambda: SimpleNamespace(has_enough_mastered=lambda u, l: False))
    test_service = SimpleNamespace(get_or_create_daily_load=lambda u, l, also=(): {
        'tests': [], 'load_date': '2026-11-09'})
    practice = SimpleNamespace(
        admit_daily_new_words=lambda u, l: {'admitted': [], 'needs_rebuild': False},
        new_word_state=lambda u, l: None)
    query = SimpleNamespace(execute=lambda: SimpleNamespace(data=[
        {'daily_session_targets': {'excluded_modules': ['flashcards']}, 'completed_blocks': []}]))
    for name in ('select', 'eq', 'limit'):
        setattr(query, name, lambda *a, **k: query)
    db = SimpleNamespace(table=lambda name: query)
    with Flask(__name__).test_request_context('/api/study-session?language_id=3'):
        body = session.build_study_session(
            db, 'u', 3, '2026-11-09', test_service=test_service,
            practice_service=practice, mpnw=lambda: 3.0)
    assert seen == {'intro': ('u', 3, date(2026, 11, 9)), 'followups': ('u', 3, '2026-11-09')}
    assert [(q['id'], q['minutes']) for q in body['queue'] if q['kind'] == 'practice'] == [('intro_reviews', 4)]


# ---------------------------------------------------------------------------
# Never-taught words met in practice start the drill (ADR-046)
# ---------------------------------------------------------------------------

@pytest.fixture
def untaught_db(monkeypatch):
    d = _Db()
    d.tables['user_word_ladder'] = [{'user_id': 'u', 'sense_id': 10, 'word_state': 'active'}]
    d.tables['user_vocabulary_knowledge'] = [
        {'user_id': 'u', 'sense_id': 11, 'p_known': 0.27, 'word_test_correct': 0},   # met in a test
        {'user_id': 'u', 'sense_id': 12, 'p_known': 0.30, 'word_test_correct': 1},   # answered right before
        {'user_id': 'u', 'sense_id': 13, 'p_known': 0.95, 'word_test_correct': 0},   # known from tests
        {'user_id': 'other', 'sense_id': 11, 'p_known': 0.10, 'word_test_correct': 3},  # another learner
    ]
    monkeypatch.setattr(idr, '_today', lambda *_a: date(2026, 11, 15))
    monkeypatch.setattr(idr, 'drillable_sense_ids', lambda _db, _u, sids: {s for s in sids if s != 15})
    return d


def _service(db, effective=10, started=0):
    from types import SimpleNamespace
    return SimpleNamespace(db=db, new_word_state=lambda _u, _l: {
        'effective': effective, 'started_today': started})


def test_untaught_sense_ids(untaught_db):
    # 10 on the ladder, 12 answered right, 13 known: not untaught; 14 has no knowledge row
    assert idr.untaught_sense_ids(untaught_db, 'u', [10, 11, 12, 13, 14, 11, None]) == [11, 14]
    assert idr.untaught_sense_ids(untaught_db, 'u', []) == []


def test_route_untaught_starts_the_drill_in_every_mode(untaught_db):
    payload = {'items': [
        {'sense_id': 10, 'exercise_id': 1},
        {'sense_id': 11, 'exercise_id': 2, 'exercise_type': 'spot_incorrect_sentence'},
        {'sense_id': 11, 'exercise_id': 3, 'exercise_type': 'semantic_discrimination'},
        {'sense_id': 12, 'exercise_id': 4},
        {'sense_id': 15, 'exercise_id': 5},                      # no gloss: cannot be drilled
        {'sense_id': 16, 'exercise_id': 6, 'prestudy_followup': True},
        {'sense_id': None, 'exercise_id': 7},                    # not tied to a word
    ]}
    out = idr.route_untaught(_service(untaught_db), 'u', 3, payload)
    assert out == {'admitted': [11], 'deferred': []}
    assert [i.get('exercise_id') for i in payload['items']] == [1, 4, 5, 6, 7]
    row = next(r for r in untaught_db.tables['user_word_ladder'] if r['sense_id'] == 11)
    assert row['word_state'] == 'intro' and row['intro_stage'] == 1
    assert row['intro_due_date'] == '2026-11-15' and row['current_ring'] == 1
    assert row['intro_history'][0]['event'] == 'overload'
    assert row['intro_history'][0]['source'] == idr.UNTAUGHT_SOURCE
    # served now in every mode
    assert idr.bypasses_quota(row)
    assert [r['sense_id'] for r in idr.select_block_rows([row], 'maintenance', 0)] == [11]


def test_route_untaught_caps_words_per_session(untaught_db):
    n = idr.UNTAUGHT_MAX_PER_SESSION + 2
    payload = {'items': [{'sense_id': 100 + i, 'exercise_id': i} for i in range(n)]}
    out = idr.route_untaught(_service(untaught_db), 'u', 3, payload)
    assert out['admitted'] == [100 + i for i in range(idr.UNTAUGHT_MAX_PER_SESSION)]
    assert out['deferred'] == [100 + i for i in range(idr.UNTAUGHT_MAX_PER_SESSION, n)]
    # over-cap words are not served plain either
    assert payload['items'] == []


def test_route_untaught_leaves_payload_when_insert_fails(untaught_db, monkeypatch):
    payload = {'items': [{'sense_id': 11, 'exercise_id': 2}]}
    orig = _Q.execute

    def boom(self):
        if self.op == 'insert':
            raise RuntimeError('duplicate key')
        return orig(self)
    monkeypatch.setattr(_Q, 'execute', boom)
    assert idr.route_untaught(_service(untaught_db), 'u', 3, payload) == {'admitted': [], 'deferred': []}
    assert payload['items'] == [{'sense_id': 11, 'exercise_id': 2}]


def _rows(first, n):
    return {'items': [{'sense_id': first + i, 'exercise_id': i} for i in range(n)]}


def test_route_untaught_stays_inside_todays_new_word_quota(untaught_db):
    service = _service(untaught_db, effective=5, started=2)
    out = idr.route_untaught(service, 'u', 3, _rows(100, 5))
    assert out == {'admitted': [100, 101, 102], 'deferred': [103, 104]}
    # the three wait for their first session: a second request adds none
    payload = _rows(200, 5)
    out = idr.route_untaught(service, 'u', 3, payload)
    assert out == {'admitted': [], 'deferred': [200, 201, 202, 203, 204]}
    assert payload['items'] == []


def test_route_untaught_admits_nothing_while_new_words_are_paused(untaught_db):
    out = idr.route_untaught(_service(untaught_db, effective=0), 'u', 3, _rows(100, 2))
    assert out == {'admitted': [], 'deferred': [100, 101]}


def test_waiting_untaught_words_take_slots_from_brand_new_ones(untaught_db, monkeypatch):
    service = _service(untaught_db, effective=5)
    idr.route_untaught(service, 'u', 3, _rows(100, 3))
    untaught_db.tables['user_word_ladder'] += [
        {'user_id': 'u', 'sense_id': 300 + i, 'word_state': 'intro', 'intro_stage': 1,
         'intro_due_date': '2026-11-15', 'intro_history': []} for i in range(5)]
    monkeypatch.setattr(idr, 'build_block', lambda _db, _u, _l, rows, gloss_lang=None: rows)
    block = idr.block_for_session(service, 'u', 3, 'acquisition')
    assert [r['sense_id'] for r in block] == [100, 101, 102, 300, 301]


def test_a_finished_or_overflow_word_is_not_waiting():
    over = {'event': 'overload', 'source': idr.UNTAUGHT_SOURCE}
    assert idr.pending_untaught([{'intro_stage': 1, 'intro_history': [over]}]) == 1
    assert idr.pending_untaught([
        {'intro_stage': 1, 'intro_history': [over, {'stage': 1, 'passed': False}]},
        {'intro_stage': 2, 'intro_history': [over]},
        {'intro_stage': 1, 'intro_history': [{'event': 'overload'}]}]) == 0


def test_a_word_written_in_kana_is_not_asked_for_its_reading():
    rd = {'shown': 'ぱふぉーまんす', 'numbered': None}
    assert not idr.asks_reading('パフォーマンス', 'ja', rd)
    assert idr.asks_reading('印刷', 'ja', rd) and idr.asks_reading('食べる', 'ja', rd)
    assert not idr.asks_reading('印刷', 'ja', None)
    assert 'read_typed' not in idr.word_formats(1, 'ja', False, True, set())


def test_a_question_straight_after_the_word_was_shown_does_not_count():
    counted = [idr.recount(1, [_att(pos, 'def_mc')], 6, ['def_mc', 'rev_mc'], shown_pos=0)['counted']
               for pos in (1, 5)]
    assert counted == [0, 1]


def test_complete_word_uses_the_shown_position_and_credits_the_reading_time(db, monkeypatch):
    credited = []
    monkeypatch.setattr('services.study_time.credit_study_time', lambda *a: credited.append(a[4]))
    res = {'sense_id': 5, 'stage': 1, 'n_words': 6, 'formats': ['def_mc', 'rev_mc'],
           'shown': {'pos': 0, 'ms': 5000}, 'attempts': [_att(1, 'def_mc') | {'ms': 2000}]}
    out = idr.complete_word(db, 'u', res)
    assert out['ok'] and out['counted'] == 0
    assert credited == [7.0]


def test_word_formats_without_wrong_options_type_the_word_instead():
    assert idr.word_formats(1, 'zh', True, True, set(), has_options=False) == [
        'read_typed', 'read_typed2', 'recall_typed']
