"""FSRS: one parameter source, the published formula, and Python and SQL agree.

data/fsrs/fsrs45_params.json is the only place the weights live:
services/vocabulary/fsrs.py reads it, and SQL public.fsrs_params() in
migrations/fsrs_params_single_source.sql is generated from it.

PUBLISHED holds numbers from the authors' own package (PyPI fsrs 1.0.0, the
same 17 weights): Python and SQL agreeing with each other did not show that both
read the weights two places off (TASK-1371).

The parity test starts a throwaway local Postgres (the binaries ship on
GitHub's ubuntu runners), applies the two migrations, and runs
public.fsrs_schedule_review next to fsrs.schedule_review on a grid of reviews.
It is skipped where no Postgres binaries are installed.
"""

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from services.vocabulary import fsrs
from tests._temp_postgres import temp_postgres

TODAY = date(2026, 12, 12)
ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / 'migrations' / 'fsrs_params_single_source.sql'
SQL = MIGRATION.read_text(encoding='utf-8')
FORMULA_SQL = (ROOT / 'migrations' / 'fsrs_published_formula.sql').read_text(encoding='utf-8')


# ---------------------------------------------------------------------------
# One source
# ---------------------------------------------------------------------------

def test_python_reads_the_json_file():
    raw = json.loads(fsrs.PARAMS_FILE.read_text(encoding='utf-8'))
    assert fsrs.DEFAULT_PARAMS['w'] == raw['w']
    assert fsrs.DEFAULT_PARAMS['request_retention'] == raw['request_retention']
    assert fsrs.DEFAULT_PARAMS['maximum_interval'] == raw['maximum_interval']
    assert len(fsrs.DEFAULT_PARAMS['w']) == 17


def test_the_migration_holds_the_generated_fsrs_params_function():
    assert fsrs.params_sql() in SQL, (
        'data/fsrs/fsrs45_params.json changed: regenerate fsrs_params() with '
        'services.vocabulary.fsrs.params_sql() and apply it')


def test_the_sql_scheduler_has_no_weights_of_its_own():
    body = FORMULA_SQL[FORMULA_SQL.index('FUNCTION public.fsrs_schedule_review('):]
    assert 'public.fsrs_params()' in body
    assert 'ARRAY[' not in body
    assert '0.9;' not in body and ':= 365' not in body


def test_a_wrong_weight_count_is_refused(tmp_path):
    p = tmp_path / 'p.json'
    p.write_text(json.dumps({'w': [1.0] * 16, 'request_retention': 0.9, 'maximum_interval': 365}))
    with pytest.raises(ValueError):
        fsrs._load_params(p)


# ---------------------------------------------------------------------------
# The published formula
# ---------------------------------------------------------------------------

# (stability, difficulty, days since last review, rating, new stability, new difficulty)
PUBLISHED = [
    (0.6, 8.5, 1, 1, 0.409922, 10),
    (0.6, 8.5, 1, 2, 0.820983, 9.3157),
    (0.6, 8.5, 1, 3, 1.747198, 8.4643),
    (0.6, 8.5, 1, 4, 4.599531, 7.6129),
    (2.4, 4.93, 2, 1, 1.138691, 6.6328),
    (2.4, 4.93, 2, 2, 3.582201, 5.7814),
    (2.4, 4.93, 2, 3, 7.141633, 4.93),
    (2.4, 4.93, 2, 4, 16.511518, 4.0786),
    (5.8, 3.0, 6, 1, 2.110731, 4.7221),
    (5.8, 3.0, 6, 2, 10.033123, 3.8707),
    (5.8, 3.0, 6, 3, 22.140187, 3.0193),
    (5.8, 3.0, 6, 4, 52.997665, 2.1679),
    (12.0, 6.0, 20, 1, 3.336262, 7.6921),
    (12.0, 6.0, 20, 2, 19.175374, 6.8407),
    (12.0, 6.0, 20, 3, 41.807443, 5.9893),
    (12.0, 6.0, 20, 4, 103.016484, 5.1379),
    (45.0, 5.0, 40, 1, 5.939742, 6.7021),
    (45.0, 5.0, 40, 2, 60.428101, 5.8507),
    (45.0, 5.0, 40, 3, 106.996646, 4.9993),
    (45.0, 5.0, 40, 4, 229.769583, 4.1479),
    (120.0, 2.0, 150, 1, 9.774469, 3.7321),
    (120.0, 2.0, 150, 2, 197.903235, 2.8807),
    (120.0, 2.0, 150, 3, 416.800919, 2.0293),
    (120.0, 2.0, 150, 4, 968.171678, 1.1779),
    (300.0, 9.5, 400, 1, 13.627975, 10),
    (300.0, 9.5, 400, 2, 322.400166, 10),
    (300.0, 9.5, 400, 3, 419.392886, 9.4543),
    (300.0, 9.5, 400, 4, 783.258948, 8.6029),
]


def _review(s, d, days, rating):
    return fsrs.schedule_review(
        fsrs.CardState(stability=s, difficulty=d, last_review=TODAY - timedelta(days=days),
                       reps=5, state='review'), rating, TODAY)


@pytest.mark.parametrize('s,d,days,rating,new_s,new_d', PUBLISHED)
def test_python_matches_the_published_package(s, d, days, rating, new_s, new_d):
    card = _review(s, d, days, rating)
    assert card.stability == pytest.approx(new_s, abs=1e-5)
    assert card.difficulty == pytest.approx(new_d, abs=1e-5)


def test_sql_matches_the_published_package(psql):
    out = _sql_results(psql, [('review', s, d, TODAY - timedelta(days=days), 5, 0, r)
                              for s, d, days, r, _, _ in PUBLISHED])
    for got, (*_, new_s, new_d) in zip(out, PUBLISHED):
        assert float(got['stability']) == pytest.approx(new_s, rel=2e-5, abs=2e-4)
        assert float(got['difficulty']) == pytest.approx(new_d, abs=2e-4)


def test_a_card_always_answered_on_time_grows_to_months():
    card, day, gaps = fsrs.CardState(state='new'), TODAY, []
    for _ in range(7):
        card = fsrs.schedule_review(card, fsrs.GOOD, day)
        gaps.append((card.due_date - day).days)
        day = card.due_date
    assert gaps == [2, 7, 21, 58, 145, 337, 365]     # the package's numbers; 365 is our maximum


def test_recall_is_the_target_on_the_due_date_in_python_and_sql(psql):
    assert fsrs.retrievability(20, 20) == pytest.approx(0.9)
    # bkt_apply_decay fades word knowledge along the same curve, from 0.1.
    known = float(psql("SELECT public.bkt_apply_decay(0.9, now() - interval '20 days', 20::real, 3);"))
    assert known == pytest.approx(0.1 + 0.8 * 0.9, abs=1e-6)


def test_a_better_answer_never_comes_back_sooner():
    for s, d, days, *_ in PUBLISHED:
        due = [_review(s, d, days, r).due_date for r in (1, 2, 3, 4)]
        assert due == sorted(due)


def test_next_gaps_are_the_gaps_each_answer_gives():
    card = fsrs.CardState(stability=10.0, difficulty=5.0, last_review=TODAY - timedelta(days=10),
                          reps=4, state='review')
    assert fsrs.next_gaps(card, TODAY) == [1, 15, 29, 67]
    assert fsrs.next_gaps(fsrs.CardState(), TODAY) == [1, 1, 2, 6]


@pytest.mark.parametrize('state', ['learning', 'relearning', 'review'])
def test_a_same_day_repeat_does_not_grow_stability(state):
    card = fsrs.CardState(stability=5.0, difficulty=5.0, last_review=TODAY, reps=3, state=state)
    assert fsrs.schedule_review(card, fsrs.EASY, TODAY).stability == pytest.approx(5.0)


@pytest.mark.parametrize('stability', [0.0, 0.1, 3.0])
def test_a_miss_never_raises_stability(stability):
    card = _review(stability, 5.0, 300, fsrs.AGAIN)
    assert card.stability <= max(stability, fsrs.MIN_STABILITY)


# ---------------------------------------------------------------------------
# A throwaway Postgres
# ---------------------------------------------------------------------------

@pytest.fixture(scope='module')
def psql():
    with temp_postgres('fsrs-pg-') as pg:
        pg.query(SQL)
        pg.query(FORMULA_SQL)
        yield pg.query


# ---------------------------------------------------------------------------
# Parity
# ---------------------------------------------------------------------------

def _cases():
    cases = []
    for rating in (1, 2, 3, 4):
        cases.append(('new', 0.0, 0.3, None, 0, 0, rating))
        for state in ('learning', 'relearning'):
            for s, d in ((0.4, 6.0), (2.4, 4.93), (9.0, 2.0)):
                cases.append((state, s, d, TODAY - timedelta(days=1), 2, 1, rating))
        for s, d, elapsed in ((0.6, 8.5, 1), (2.4, 4.93, 3), (5.8, 3.0, 6), (12.0, 6.0, 20),
                              (45.0, 5.0, 40), (120.0, 2.0, 150), (300.0, 9.5, 400)):
            cases.append(('review', s, d, TODAY - timedelta(days=elapsed), 7, 2, rating))
    return cases


def _sql_results(psql, cases):
    rows = ',\n'.join(
        "({i}, {s}::real, {d}::real, {lr}, {reps}, {lapses}, '{st}', {r})".format(
            i=i, s=s, d=d, lr=f"DATE '{lr.isoformat()}'" if lr else 'NULL::date',
            reps=reps, lapses=lapses, st=st, r=r)
        for i, (st, s, d, lr, reps, lapses, r) in enumerate(cases))
    out = psql(
        'SELECT public.fsrs_schedule_review(s, d, lr, reps, lapses, st, r, '
        f"DATE '{TODAY.isoformat()}')::text\n"
        f'FROM (VALUES {rows}) v(i, s, d, lr, reps, lapses, st, r) ORDER BY i;')
    return [json.loads(line) for line in out.splitlines() if line.strip()]


def test_python_and_sql_schedule_the_same_reviews(psql):
    cases = _cases()
    sql = _sql_results(psql, cases)
    assert len(sql) == len(cases)
    for case, got in zip(cases, sql):
        st, s, d, lr, reps, lapses, rating = case
        card = fsrs.CardState(stability=s, difficulty=d, last_review=lr,
                              reps=reps, lapses=lapses, state=st)
        py = fsrs.schedule_review(card, rating, TODAY)

        assert got['state'] == py.state, case
        assert got['reps'] == py.reps, case
        assert got['lapses'] == py.lapses, case
        # SQL computes in real (float4) and rounds to 4 places.
        assert float(got['stability']) == pytest.approx(py.stability, rel=2e-5, abs=2e-4), case
        assert float(got['difficulty']) == pytest.approx(py.difficulty, rel=2e-5, abs=2e-4), case

        # Since 2026-12-13 (owner: "Tomorrow") Again/Hard learning steps are due the next
        # day in Python as well, as they always were in SQL: the due dates are equal.
        assert date.fromisoformat(got['due_date']) == py.due_date, case


def test_a_failed_card_is_due_tomorrow_not_today():
    card = fsrs.CardState(stability=5.0, difficulty=5.0, last_review=TODAY - timedelta(days=10),
                          reps=3, lapses=0, state='review')
    assert fsrs.schedule_review(card, 1, TODAY).due_date == TODAY + timedelta(days=1)
    new = fsrs.CardState(state='new')
    assert fsrs.schedule_review(new, 2, TODAY).due_date == TODAY + timedelta(days=1)


def test_sql_reads_the_weights_from_fsrs_params(psql):
    w = json.loads(psql("SELECT public.fsrs_params()->'w';"))
    assert w == fsrs.DEFAULT_PARAMS['w']
    # A new card rated Good gets w[2] as its stability in both implementations.
    got = json.loads(psql(
        "SELECT public.fsrs_schedule_review(0, 0.3, NULL, 0, 0, 'new', 3, DATE '2026-12-12')::text;"))
    assert float(got['stability']) == pytest.approx(fsrs.DEFAULT_PARAMS['w'][2], abs=1e-4)
