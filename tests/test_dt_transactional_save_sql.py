"""ADR-061: migrations/dt_transactional_save.sql against a throwaway Postgres.

The five tables are minimal copies of the live ones (same column names, types, NOT NULLs, the
UNIQUE keys and the CHECKs that matter here; foreign keys to tables the functions never touch
are left out). Skipped where no Postgres binaries are installed.
"""

import json
import time
from pathlib import Path

import pytest

from tests._temp_postgres import temp_postgres

MIGRATION = Path(__file__).resolve().parents[1] / 'migrations' / 'dt_transactional_save.sql'
ROLLBACK = Path(__file__).resolve().parents[1] / 'migrations' / 'dt_transactional_save_rollback.sql'

SCHEMA = """
CREATE TABLE public.dt_submission (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id uuid NOT NULL, passage_id bigint NOT NULL, l1_language_id integer NOT NULL,
    reproduction text NOT NULL, modality text NOT NULL DEFAULT 'text', idempotency_key text,
    created_at timestamptz DEFAULT now());
CREATE TABLE public.dt_error_instance (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    submission_id bigint NOT NULL REFERENCES public.dt_submission(id),
    span_reproduction jsonb NOT NULL, span_reference jsonb NOT NULL,
    category text NOT NULL, subtype text NOT NULL, source text NOT NULL,
    severity text NOT NULL CHECK (severity IN ('minor','major','critical')),
    learner_form text NOT NULL, corrected_form text NOT NULL, explanation text NOT NULL,
    confidence real NOT NULL, is_mistake boolean DEFAULT false,
    created_at timestamptz DEFAULT now(), taxonomy_version smallint,
    explanation_variant text, sentence_index smallint, model_note text);
CREATE TABLE public.dt_grade (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    submission_id bigint NOT NULL UNIQUE REFERENCES public.dt_submission(id) ON DELETE CASCADE,
    scores jsonb NOT NULL, overall_band smallint NOT NULL CHECK (overall_band BETWEEN 1 AND 4),
    diff jsonb NOT NULL, grader_trace jsonb NOT NULL, created_at timestamptz DEFAULT now());
CREATE TABLE public.dt_repair_session (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    submission_id bigint NOT NULL UNIQUE REFERENCES public.dt_submission(id) ON DELETE CASCADE,
    user_id uuid NOT NULL, l2_language_id integer NOT NULL, l1_language_id integer NOT NULL,
    status text NOT NULL CHECK (status IN ('open','finished','bypassed','abandoned')),
    n_sentences smallint NOT NULL, n_flagged smallint NOT NULL, n_steps smallint NOT NULL,
    grade_tier text, prompt_version text, hint_version text NOT NULL, settings jsonb NOT NULL,
    closed_early boolean, total_ms integer,
    created_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz);
CREATE TABLE public.dt_repair_item (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_id bigint NOT NULL REFERENCES public.dt_repair_session(id) ON DELETE CASCADE,
    user_id uuid NOT NULL, submission_id bigint NOT NULL,
    error_id bigint NOT NULL REFERENCES public.dt_error_instance(id) ON DELETE CASCADE,
    l2_language_id integer NOT NULL, sentence_index smallint NOT NULL, step_order smallint,
    step_kind text NOT NULL, ladder text NOT NULL, location_available boolean NOT NULL,
    subtype text NOT NULL, severity text NOT NULL, confidence real,
    repro_start integer NOT NULL, repro_end integer NOT NULL, ref_start integer NOT NULL,
    ref_end integer NOT NULL, span_start smallint, span_end smallint,
    sitting smallint NOT NULL DEFAULT 0, hint_level smallint NOT NULL DEFAULT 0,
    n_checks smallint NOT NULL DEFAULT 0, queue_status text NOT NULL DEFAULT 'none',
    active jsonb, outcome text, created_at timestamptz NOT NULL DEFAULT now());
"""

USER = '00000000-0000-0000-0000-000000000001'


def _error(**kw):
    row = {'span_reproduction': {'start': 0, 'end': 3}, 'span_reference': {'start': 0, 'end': 3},
           'category': 'lexical', 'subtype': 'word_choice', 'source': 'interlingual',
           'severity': 'minor', 'learner_form': 'a', 'corrected_form': 'b', 'explanation': 'x',
           'confidence': 0.8, 'is_mistake': False}
    row.update(kw)
    return row


def _lit(value) -> str:
    return "'" + json.dumps(value).replace("'", "''") + "'::jsonb"


def _save(submission_id, reproduction, errors, *, band=3, key='k1'):
    return (
        "SELECT public.dt_save_graded_submission("
        f"{submission_id}::bigint, '{reproduction}', '{key}', {_lit(errors)}, "
        f"{_lit({'a': 1})}, {band}::smallint, {_lit([])}, {_lit({'tier': 'tier2'})})::text;")


@pytest.fixture()
def pg():
    with temp_postgres('dt-save-pg-') as p:
        p.query(SCHEMA)
        p.query(MIGRATION.read_text(encoding='utf-8'))
        p.query(f"INSERT INTO public.dt_submission (user_id, passage_id, l1_language_id, reproduction) "
                f"VALUES ('{USER}', 1, 1, ''), ('{USER}', 2, 1, '');")
        yield p


def _count(pg, table, where='true'):
    return int(pg.query(f'SELECT count(*) FROM public.{table} WHERE {where};').strip())


# ---------------------------------------------------------------------------
# dt_save_graded_submission
# ---------------------------------------------------------------------------

def test_saves_reproduction_errors_and_grade(pg):
    out = json.loads(pg.query(_save(1, 'my text', [_error(), _error(severity='major')])))
    assert out['saved'] is True and len(out['error_ids']) == 2
    assert pg.query('SELECT reproduction, idempotency_key FROM public.dt_submission WHERE id = 1;').strip() \
        == 'my text|k1'
    assert _count(pg, 'dt_error_instance', 'submission_id = 1') == 2
    assert _count(pg, 'dt_grade', 'submission_id = 1') == 1
    # a key the table does not have is ignored; the table default fills created_at
    out = json.loads(pg.query(_save(2, 'x', [_error(not_a_column='ignored', sentence_index=3)])))
    assert out['saved'] is True
    assert pg.query('SELECT sentence_index FROM public.dt_error_instance WHERE submission_id = 2;').strip() == '3'
    assert pg.query('SELECT created_at IS NOT NULL FROM public.dt_error_instance WHERE submission_id = 2;').strip() == 't'


def test_a_second_save_changes_nothing(pg):
    pg.query(_save(1, 'winner', [_error()]))
    out = json.loads(pg.query(_save(1, 'loser', [_error(), _error()], key='k2')))
    assert out == {'saved': False}
    assert pg.query('SELECT reproduction, idempotency_key FROM public.dt_submission WHERE id = 1;').strip() \
        == 'winner|k1'
    assert _count(pg, 'dt_error_instance', 'submission_id = 1') == 1
    assert _count(pg, 'dt_grade', 'submission_id = 1') == 1


def test_several_attempts_by_one_user_on_one_passage_are_all_saved(pg):
    """A retry is a new dt_submission for the same (user, passage); each is graded and kept.
    Only a second save of the SAME submission is refused."""
    pg.query(f"INSERT INTO public.dt_submission (user_id, passage_id, l1_language_id, reproduction) "
             f"VALUES ('{USER}', 1, 1, ''), ('{USER}', 1, 1, '');")   # ids 3 and 4: passage 1 again
    for sid, text, band in ((1, 'first try', 2), (3, 'second try', 3), (4, 'third try', 4)):
        out = json.loads(pg.query(_save(sid, text, [_error()], band=band, key=f'k{sid}')))
        assert out['saved'] is True
    assert _count(pg, 'dt_submission', f"user_id = '{USER}' AND passage_id = 1") == 3
    assert _count(pg, 'dt_grade', 'submission_id IN (1, 3, 4)') == 3
    assert _count(pg, 'dt_error_instance', 'submission_id IN (1, 3, 4)') == 3
    assert pg.query('SELECT string_agg(reproduction, \',\' ORDER BY id) FROM public.dt_submission '
                    'WHERE id IN (1, 3, 4);').strip() == 'first try,second try,third try'
    # a repeat of a finished submission is still refused, whoever sends it
    assert json.loads(pg.query(_save(3, 'overwrite', [_error()], key='x'))) == {'saved': False}


def test_a_failed_error_insert_leaves_nothing_behind(pg):
    bad = _error(severity='catastrophic')               # violates the severity CHECK
    r = pg.query(_save(1, 'half', [_error(), bad]), check=False)
    assert r.returncode != 0 and 'severity' in r.stderr
    assert _count(pg, 'dt_error_instance') == 0         # the good row was rolled back too
    assert _count(pg, 'dt_grade') == 0
    assert pg.query('SELECT reproduction FROM public.dt_submission WHERE id = 1;').strip() == ''
    # and the retry then saves normally
    assert json.loads(pg.query(_save(1, 'retry', [_error()])))['saved'] is True


def test_a_failed_grade_insert_rolls_the_errors_back(pg):
    r = pg.query(_save(1, 'half', [_error()], band=9), check=False)   # overall_band CHECK
    assert r.returncode != 0
    assert _count(pg, 'dt_error_instance') == 0 and _count(pg, 'dt_grade') == 0


def test_no_errors_and_unknown_submission(pg):
    assert json.loads(pg.query(_save(1, 'clean', [])))['saved'] is True
    assert _count(pg, 'dt_error_instance') == 0 and _count(pg, 'dt_grade', 'submission_id = 1') == 1
    r = pg.query(_save(999, 'x', []), check=False)
    assert r.returncode != 0 and 'not found' in r.stderr
    assert _count(pg, 'dt_grade') == 1


def test_concurrent_saves_of_one_submission_leave_one_set_of_rows(pg):
    slow = ("BEGIN;\n" + _save(1, 'first', [_error(), _error()], key='a')
            + "\nSELECT pg_sleep(1.5);\nCOMMIT;\n")
    a = pg.popen(slow)
    time.sleep(0.5)                                      # a holds the lock inside its transaction
    b = pg.popen(_save(1, 'second', [_error(), _error(), _error()], key='b'))
    out_a, err_a = a.communicate(timeout=30)
    out_b, err_b = b.communicate(timeout=30)
    assert a.returncode == 0 and b.returncode == 0, (err_a, err_b)
    assert '"saved": true' in out_a or '"saved":true' in out_a.replace(' ', '')
    assert '"saved": false' in out_b or '"saved":false' in out_b.replace(' ', '')
    assert _count(pg, 'dt_error_instance', 'submission_id = 1') == 2
    assert _count(pg, 'dt_grade', 'submission_id = 1') == 1
    assert pg.query('SELECT reproduction FROM public.dt_submission WHERE id = 1;').strip() == 'first'


# ---------------------------------------------------------------------------
# dt_save_repair_session
# ---------------------------------------------------------------------------

def _session(submission_id=1, status='open'):
    return {'submission_id': submission_id, 'user_id': USER, 'l2_language_id': 1, 'l1_language_id': 2,
            'status': status, 'n_sentences': 3, 'n_flagged': 1, 'n_steps': 1, 'hint_version': 'h1',
            'settings': {'x': 1}}


def _item(error_id, order=0, **kw):
    row = {'user_id': USER, 'submission_id': 1, 'error_id': error_id, 'l2_language_id': 1,
           'sentence_index': 0, 'step_order': order, 'step_kind': 'repair', 'ladder': 'full',
           'location_available': True, 'subtype': 'word_choice', 'severity': 'minor',
           'repro_start': 0, 'repro_end': 3, 'ref_start': 0, 'ref_end': 3, 'active': {'a': 1}}
    row.update(kw)
    return row


def _save_session(session, items):
    return f"SELECT public.dt_save_repair_session({_lit(session)}, {_lit(items)})::text;"


def _error_ids(pg):
    pg.query(_save(1, 'text', [_error(), _error()]))
    return [int(x) for x in pg.query('SELECT id FROM public.dt_error_instance ORDER BY id;').split()]


def test_creates_a_session_with_its_items(pg):
    e1, e2 = _error_ids(pg)
    out = json.loads(pg.query(_save_session(_session(), [_item(e1, 0), _item(e2, 1, severity='major')])))
    assert out['created'] is True and out['items_inserted'] == 2
    assert out['session']['status'] == 'open' and out['session']['submission_id'] == 1
    assert isinstance(out['session']['id'], int)
    rows = pg.query('SELECT session_id, step_order, sitting, queue_status FROM public.dt_repair_item '
                    'ORDER BY step_order;').split()
    assert rows == [f"{out['session']['id']}|0|0|none", f"{out['session']['id']}|1|0|none"]


def test_a_second_call_returns_the_session_and_adds_no_items(pg):
    e1, e2 = _error_ids(pg)
    first = json.loads(pg.query(_save_session(_session(), [_item(e1)])))
    again = json.loads(pg.query(_save_session(_session(), [_item(e1), _item(e2, 1)])))
    assert again['created'] is False and again['items_inserted'] == 0
    assert again['session']['id'] == first['session']['id']
    assert _count(pg, 'dt_repair_item') == 1


def test_a_session_without_items_gets_them(pg):
    e1, _ = _error_ids(pg)
    pg.query(_save_session(_session(), []))              # e.g. the leftover of an old failed insert
    assert _count(pg, 'dt_repair_session') == 1 and _count(pg, 'dt_repair_item') == 0
    out = json.loads(pg.query(_save_session(_session(), [_item(e1)])))
    assert out['created'] is False and out['items_inserted'] == 1


def test_a_failed_items_insert_leaves_no_session(pg):
    e1, _ = _error_ids(pg)
    r = pg.query(_save_session(_session(), [_item(e1), _item(999999)]), check=False)  # bad error_id FK
    assert r.returncode != 0
    assert _count(pg, 'dt_repair_session') == 0 and _count(pg, 'dt_repair_item') == 0


def test_concurrent_session_saves_insert_the_items_once(pg):
    e1, e2 = _error_ids(pg)
    slow = ("BEGIN;\n" + _save_session(_session(), [_item(e1), _item(e2, 1)])
            + "\nSELECT pg_sleep(1.5);\nCOMMIT;\n")
    a = pg.popen(slow)
    time.sleep(0.5)
    b = pg.popen(_save_session(_session(), [_item(e1), _item(e2, 1)]))
    _, err_a = a.communicate(timeout=30)
    out_b, err_b = b.communicate(timeout=30)
    assert a.returncode == 0 and b.returncode == 0, (err_a, err_b)
    assert json.loads(out_b)['created'] is False
    assert _count(pg, 'dt_repair_session') == 1 and _count(pg, 'dt_repair_item') == 2


# ---------------------------------------------------------------------------
# The helper and the grants
# ---------------------------------------------------------------------------

def test_the_helper_only_writes_its_three_tables(pg):
    r = pg.query("SELECT public.dt_json_insert('dt_grade', '[{\"submission_id\": 1}]'::jsonb);", check=False)
    assert r.returncode != 0 and 'not allowed' in r.stderr


def test_the_functions_are_service_role_only(pg):
    acl = pg.query("SELECT proname, coalesce(proacl::text, 'NULL') FROM pg_proc "
                   "WHERE pronamespace = 'public'::regnamespace AND proname LIKE 'dt\\_%' ORDER BY 1;")
    lines = [ln for ln in acl.splitlines() if ln]
    assert len(lines) == 3
    for ln in lines:
        assert 'service_role=X/postgres' in ln and 'anon' not in ln and 'authenticated' not in ln, ln
        assert '=X/' not in ln.replace('service_role=X/', '').replace('postgres=X/', ''), ln  # no PUBLIC grant


def test_the_rollback_drops_them(pg):
    pg.query(ROLLBACK.read_text(encoding='utf-8'))
    assert pg.query("SELECT count(*) FROM pg_proc WHERE proname LIKE 'dt\\_%save%' OR proname = 'dt_json_insert';"
                    ).strip() == '0'
