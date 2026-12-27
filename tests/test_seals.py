"""The seal calendar on Today (services/seals.py, ADR-081)."""

from datetime import date, datetime, timezone

from services import seals


class _Query:
    def __init__(self, db, table):
        self.db, self.table, self.filters, self._update = db, table, [], None

    def select(self, *_a, **_k):
        return self

    def eq(self, col, val):
        self.filters.append(lambda r: r.get(col) == val)
        return self

    def gte(self, col, val):
        self.filters.append(lambda r: str(r.get(col)) >= str(val))
        return self

    def lte(self, col, val):
        self.filters.append(lambda r: str(r.get(col)) <= str(val))
        return self

    def in_(self, col, vals):
        self.filters.append(lambda r: r.get(col) in vals)
        return self

    def or_(self, _expr):  # the service re-checks every date itself
        return self

    def limit(self, _n):
        return self

    def update(self, values):
        self._update = values
        return self

    def execute(self):
        rows = [r for r in self.db.rows.get(self.table, []) if all(f(r) for f in self.filters)]
        if self._update is not None:
            for r in rows:
                r.update(self._update)
            self.db.updates.append((self.table, self._update))
        return type('R', (), {'data': rows})()


class FakeDB:
    def __init__(self, rows):
        self.rows, self.updates = rows, []

    def table(self, name):
        return _Query(self, name)


U, ZH, JA, ES = 'u1', 1, 3, 5
NOW = datetime(2026, 12, 19, 3, 0, tzinfo=timezone.utc)


def _db():
    return FakeDB({
        'daily_test_loads': [
            {'id': 1, 'user_id': U, 'language_id': JA, 'load_date': '2026-12-16',
             'completed_blocks': ['flashcards_1', 'session_done'], 'completed_test_ids': []},
            {'id': 2, 'user_id': U, 'language_id': JA, 'load_date': '2026-12-13',
             'completed_blocks': ['practice_maint_1'], 'completed_test_ids': []},
            {'id': 3, 'user_id': U, 'language_id': JA, 'load_date': '2026-12-12',
             'completed_blocks': [], 'completed_test_ids': []},          # loaded, nothing done
            {'id': 4, 'user_id': U, 'language_id': JA, 'load_date': '2026-11-30',
             'completed_blocks': ['flashcards_1'], 'completed_test_ids': []},  # other month
            {'id': 5, 'user_id': 'other', 'language_id': JA, 'load_date': '2026-12-14',
             'completed_blocks': ['session_done'], 'completed_test_ids': []},
        ],
        'user_exercise_sessions': [
            {'user_id': U, 'language_id': JA, 'load_date': '2026-12-09', 'completed_ids': [7]},
        ],
        'user_vocabulary_knowledge': [
            # 16 Dec (Sydney is UTC+11): two new words, the known one wins
            {'user_id': U, 'language_id': JA, 'sense_id': 10, 'status': 'learning', 'p_known': 0.4,
             'created_at': '2026-12-15T22:00:00+00:00', 'last_evidence_at': None},
            {'user_id': U, 'language_id': JA, 'sense_id': 11, 'status': 'known', 'p_known': 0.9,
             'created_at': '2026-12-16T01:00:00+00:00', 'last_evidence_at': None},
            # 13 Dec: nothing new, one word practised
            {'user_id': U, 'language_id': JA, 'sense_id': 12, 'status': 'probably_known',
             'p_known': 0.7, 'created_at': '2026-10-01T00:00:00+00:00',
             'last_evidence_at': '2026-12-13T02:00:00+00:00'},
            # 18 Dec: a word met with no other record still means a studied day
            {'user_id': U, 'language_id': JA, 'sense_id': 13, 'status': 'encountered',
             'p_known': 0.1, 'created_at': '2026-12-18T03:00:00+00:00', 'last_evidence_at': None},
        ],
        'dim_word_senses': [
            {'id': 10, 'dim_vocabulary': {'lemma': 'たべる'}},
            {'id': 11, 'dim_vocabulary': {'lemma': 'お茶'}},
            {'id': 12, 'dim_vocabulary': {'lemma': '涙'}},
            {'id': 13, 'dim_vocabulary': [{'lemma': '橋'}]},
        ],
    })


def test_month_of_seals():
    out = seals.month_seals(_db(), U, JA, date(2026, 12, 1), 'Australia/Sydney', now=NOW)
    assert out['month'] == '2026-12' and out['today'] == '2026-12-19'
    assert out['days_in_month'] == 31 and out['first_weekday'] == 1 and out['complete'] is False
    by = {d['date']: d for d in out['days']}
    assert sorted(by) == ['2026-12-09', '2026-12-13', '2026-12-16', '2026-12-18']
    assert by['2026-12-16'] == {'date': '2026-12-16', 'kind': 'full', 'word': 'お茶',
                                'glyph': '茶', 'how': 'learnt'}
    assert by['2026-12-13']['kind'] == 'part' and by['2026-12-13']['glyph'] == '涙'
    assert by['2026-12-13']['how'] == 'met'
    assert by['2026-12-18']['glyph'] == '橋'
    assert by['2026-12-09'] == {'date': '2026-12-09', 'kind': 'part', 'word': None,
                                'glyph': None, 'how': None}


def test_a_past_month_is_complete():
    out = seals.month_seals(_db(), U, JA, date(2026, 11, 1), 'UTC', now=NOW)
    assert out['complete'] is True
    assert [d['date'] for d in out['days']] == ['2026-11-30']


def test_glyphs():
    assert seals.glyph_for('お茶', JA) == '茶'
    assert seals.glyph_for('たべる', JA) == 'た'       # no Han character: the first one
    assert seals.glyph_for('朋友', ZH) == '朋'
    assert seals.glyph_for('¡hola!', ES) == 'H'
    assert seals.glyph_for('straße', 6) == 'S'
    assert seals.glyph_for('', ZH) is None and seals.glyph_for(None, ES) is None


def test_parse_month():
    today = date(2026, 12, 19)
    assert seals.parse_month(None, today) == date(2026, 12, 1)
    assert seals.parse_month('2026-02', today) == date(2026, 2, 1)
    for bad in ('2026-13', '26-01', '2026-1', 'x'):
        assert seals.parse_month(bad, today) is None


def _payload(*done, bonus_open=False):
    queue = [{'id': f'b{i}', 'is_completed': d} for i, d in enumerate(done)]
    if bonus_open:
        queue.append({'id': 'tail', 'is_bonus': True, 'is_completed': False})
    return {'load_date': '2026-12-12', 'queue': queue}


def test_session_done_is_recorded_once_and_only_when_the_queue_is_done():
    db = _db()
    assert seals.mark_session_done(db, U, JA, '2026-12-12', _payload(True, False)) is False
    assert db.updates == []
    assert seals.mark_session_done(db, U, JA, '2026-12-12', _payload(True, True, bonus_open=True))
    assert db.updates == [('daily_test_loads', {'completed_blocks': ['session_done']})]
    assert seals.mark_session_done(db, U, JA, '2026-12-12', _payload(True, True))
    assert len(db.updates) == 1                     # already marked: no second write
    assert seals.mark_session_done(db, U, JA, '2026-12-12', {'queue': []}) is False


def test_session_done_never_raises():
    class Broken:
        def table(self, _):
            raise RuntimeError('down')
    assert seals.mark_session_done(Broken(), U, JA, '2026-12-12', _payload(True)) is False


# ---------------------------------------------------------------- month-end scroll

def test_month_end_scroll_opens_once_per_learner_in_the_first_week():
    db = FakeDB({'users': [{'id': U, 'exercise_preferences': {'session_size': 15}}]})
    assert seals.take_month_end(db, U, date(2026, 12, 27)) is None      # late in the month
    assert seals.take_month_end(db, U, date(2027, 1, 7)) == '2026-12'
    assert db.updates == [('users', {'exercise_preferences': {'session_size': 15, 'month_end_seen': '2026-12'}})]
    seen = FakeDB({'users': [{'id': U, 'exercise_preferences': {'month_end_seen': '2026-12'}}]})
    assert seals.take_month_end(seen, U, date(2027, 1, 7)) is None       # another device or language
    assert seals.take_month_end(seen, U, date(2027, 2, 1)) == '2027-01'


def test_month_end_scroll_stays_closed_when_it_cannot_be_recorded():
    class Broken:
        def table(self, _):
            raise RuntimeError('down')
    assert seals.take_month_end(Broken(), U, date(2027, 1, 1)) is None


# ---------------------------------------------------------------- routes

def _route_app():
    from flask import Flask
    return Flask(__name__)


def _call(fn, path, monkeypatch, method='GET', json_body=None):
    import json
    from flask import g
    from routes import study_session as ss
    monkeypatch.setattr(ss, 'get_db', lambda: 'db')
    monkeypatch.setattr(ss, 'plan_timezone', lambda *a: 'UTC')
    app = _route_app()
    with app.test_request_context(path, method=method, json=json_body):
        g.current_user_id = 'user-1'
        resp = fn.__wrapped__()
    code = resp[1] if isinstance(resp, tuple) else resp.status_code
    resp = resp[0] if isinstance(resp, tuple) else resp
    return code, json.loads(resp.get_data())


def test_seals_route_reads_one_month(monkeypatch):
    from routes import study_session as ss
    seen = {}

    def fake(db, user_id, language_id, month, tz):
        seen.update(user=user_id, lang=language_id, month=month, tz=tz)
        return {'month': month.strftime('%Y-%m'), 'days': []}
    monkeypatch.setattr(ss._seals, 'month_seals', fake)
    code, body = _call(ss.get_seals, '/api/study-session/seals?language_id=3&month=2026-11', monkeypatch)
    assert code == 200 and body['month'] == '2026-11'
    assert seen == {'user': 'user-1', 'lang': 3, 'month': date(2026, 11, 1), 'tz': 'UTC'}
    code, _ = _call(ss.get_seals, '/api/study-session/seals?language_id=3&month=2026-13', monkeypatch)
    assert code == 400
    code, _ = _call(ss.get_seals, '/api/study-session/seals', monkeypatch)
    assert code == 400


def test_seal_route_checks_the_queue_on_the_server(monkeypatch):
    from routes import study_session as ss
    marked = []
    monkeypatch.setattr(ss, '_build', lambda db, u, lang: {'load_date': '2026-12-19', 'queue': [
        {'id': 'a', 'is_completed': True}]})
    monkeypatch.setattr(ss._seals, 'mark_session_done',
                        lambda db, u, lang, d, payload: marked.append((u, lang, d)) or True)
    code, body = _call(ss.seal_session, '/api/study-session/seal', monkeypatch, 'POST',
                       {'language_id': 3})
    assert code == 200 and body['sealed'] is True and body['load_date'] == '2026-12-19'
    assert marked == [('user-1', 3, '2026-12-19')]


def test_month_end_route_asks_with_the_learners_date(monkeypatch):
    from routes import study_session as ss
    asked = []
    monkeypatch.setattr(ss, 'local_date', lambda tz: date(2027, 1, 2))
    monkeypatch.setattr(ss._seals, 'take_month_end', lambda db, u, today: asked.append((u, today)) or '2026-12')
    code, body = _call(ss.month_end, '/api/study-session/month-end', monkeypatch, 'POST', {'language_id': 3})
    assert code == 200 and body['month'] == '2026-12' and asked == [('user-1', date(2027, 1, 2))]
    code, _ = _call(ss.month_end, '/api/study-session/month-end', monkeypatch, 'POST', {})
    assert code == 400
