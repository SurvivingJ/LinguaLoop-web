"""FSRS-4.5: one parameter source, and Python and SQL agree on the same reviews.

data/fsrs/fsrs45_params.json is the only place the weights live:
services/vocabulary/fsrs.py reads it, and SQL public.fsrs_params() in
migrations/fsrs_params_single_source.sql is generated from it.

The parity test starts a throwaway local Postgres (the binaries ship on
GitHub's ubuntu runners), applies that migration, and runs
public.fsrs_schedule_review next to fsrs.schedule_review on a grid of reviews.
It is skipped where no Postgres binaries are installed.
"""

import glob
import json
import os
import shutil
import socket
import subprocess
import tempfile
from datetime import date, timedelta
from pathlib import Path

import pytest

from services.vocabulary import fsrs

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / 'migrations' / 'fsrs_params_single_source.sql'
SQL = MIGRATION.read_text(encoding='utf-8')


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
    body = SQL[SQL.index('FUNCTION public.fsrs_schedule_review('):]
    assert 'public.fsrs_params()' in body
    assert 'ARRAY[' not in body
    assert '0.9;' not in body and ':= 365' not in body


def test_a_wrong_weight_count_is_refused(tmp_path):
    p = tmp_path / 'p.json'
    p.write_text(json.dumps({'w': [1.0] * 16, 'request_retention': 0.9, 'maximum_interval': 365}))
    with pytest.raises(ValueError):
        fsrs._load_params(p)


# ---------------------------------------------------------------------------
# A throwaway Postgres
# ---------------------------------------------------------------------------

def _pg_bin():
    for d in sorted(glob.glob('/usr/lib/postgresql/*/bin'), reverse=True):
        if os.path.exists(os.path.join(d, 'initdb')):
            return d
    found = shutil.which('initdb')
    return os.path.dirname(found) if found else None


def _free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


@pytest.fixture(scope='module')
def psql():
    bindir = _pg_bin()
    if not bindir:
        pytest.skip('no Postgres binaries installed')
    as_user = []
    if os.geteuid() == 0:                       # initdb refuses to run as root
        if not shutil.which('runuser'):
            pytest.skip('running as root without runuser')
        try:
            import pwd
            pwd.getpwnam('postgres')
        except KeyError:
            pytest.skip('running as root and there is no postgres user')
        as_user = ['runuser', '-u', 'postgres', '--']

    work = tempfile.mkdtemp(prefix='fsrs-pg-')
    os.chmod(work, 0o777)
    data, port = os.path.join(work, 'data'), _free_port()
    run = lambda *cmd: subprocess.run(as_user + list(cmd), capture_output=True, text=True, timeout=60)  # noqa: E731
    r = run(os.path.join(bindir, 'initdb'), '-D', data, '-A', 'trust', '-U', 'postgres', '--no-sync')
    if r.returncode:
        shutil.rmtree(work, ignore_errors=True)
        pytest.skip('initdb failed: ' + r.stderr[-300:])
    r = run(os.path.join(bindir, 'pg_ctl'), '-D', data, '-w', '-l', os.path.join(work, 'log'),
            '-o', f"-p {port} -k {work} -c listen_addresses='' -c fsync=off", 'start')
    if r.returncode:
        shutil.rmtree(work, ignore_errors=True)
        pytest.skip('postgres did not start: ' + r.stderr[-300:])

    def query(sql):
        out = subprocess.run(
            [os.path.join(bindir, 'psql'), '-h', work, '-p', str(port), '-U', 'postgres',
             '-d', 'postgres', '-X', '-q', '-A', '-t', '-v', 'ON_ERROR_STOP=1'],
            input=sql, capture_output=True, text=True, timeout=60)
        assert out.returncode == 0, out.stderr
        return out.stdout

    try:
        query('CREATE ROLE anon; CREATE ROLE authenticated; CREATE ROLE service_role;')
        query(SQL)
        yield query
    finally:
        run(os.path.join(bindir, 'pg_ctl'), '-D', data, '-m', 'immediate', 'stop')
        shutil.rmtree(work, ignore_errors=True)


# ---------------------------------------------------------------------------
# Parity
# ---------------------------------------------------------------------------

TODAY = date(2026, 12, 12)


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
