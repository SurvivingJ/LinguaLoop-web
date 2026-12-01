"""ADR-075 (PROPOSED) - measured time estimates. Prep only: nothing here is wired into the planner.

Pins four things:
  1. the arithmetic (quantile, the measured value used as it is, clamps) in services/time_estimates.py;
  2. the dedicated test account can never influence an estimate - not in Python, not in the SQL draft,
     and not in the existing nightly refresh, which has no exclusion today;
  3. the SQL draft and the Python module agree on every constant;
  4. nothing live imports the module yet (so this cannot change a plan by accident).
"""

import re
from pathlib import Path

import numpy as np
import pytest

from config import Config
from routes.study_session import _FLASHCARD_CARDS_PER_BLOCK
from scripts.audit_time_estimates import build_report
from services import time_estimates as te
from services.study_time import KIND_CAPS_SECONDS

REPO = Path(__file__).resolve().parents[1]
DRAFT = (REPO / 'migrations' / 'measured_time_estimates.sql').read_text(encoding='utf-8')
PHASE13 = (REPO / 'migrations' / 'archive' / 'phase13_refresh_practice_time_estimates.sql').read_text(encoding='utf-8')

TEST_ACCOUNT_ID = '110fb390-0c84-4852-bb52-f7cca62a91cc'
OWNER_ID = 'de6fd05b-0871-45d4-a2d8-0195fdf5355e'

# One real sitting: 52 flashcard reviews (seconds per card), median 2, p90 3.9. Owner's account.
OWNER_CARD_SECONDS = [1] * 21 + [2] * 17 + [3] * 6 + [4] * 3 + [5] * 4 + [11]


# ---------------------------------------------------------------------------
# 1. arithmetic
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('q', [0.0, 0.25, 0.5, 0.75, 0.9, 1.0])
def test_quantile_matches_sql_percentile_cont(q):
    data = [3, 1, 4, 1, 5, 9, 2, 6, 5, 3, 5]
    assert te.quantile(data, q) == pytest.approx(float(np.percentile(data, q * 100, method='linear')))


def test_quantile_edge_cases():
    assert te.quantile([], 0.5) is None
    assert te.quantile([7], 0.9) == 7


def test_the_measured_value_is_used_as_it_is_not_blended_with_the_seed():
    """Owner, 2026-12-01: use the measured values, do not blend them with the guess."""
    assert not hasattr(te, 'blend') and not hasattr(te, 'DEFAULT_PRIOR_WEIGHT')
    seconds = [2.0] * 8                                    # every card took 2 s
    for seed in (0.5, 4.7, 40.0):                          # whatever the guess was...
        est = te.estimate_minutes(seed, seconds, units_per_slot=10)
        assert est.minutes == pytest.approx(10 * 2 / 60, abs=0.01) or est.minutes == te.DEFAULT_FLOOR_MINUTES
    assert te.estimate_minutes(4.7, seconds, units_per_slot=10).minutes == pytest.approx(0.33, abs=0.01)


def test_too_few_samples_keep_the_seed_unchanged():
    est = te.estimate_minutes(4.7, [2] * 7, units_per_slot=10)
    assert (est.minutes, est.source, est.n) == (4.7, 'seed', 7)          # the minimum is 8 samples
    assert te.estimate_minutes(4.7, [2] * 8, units_per_slot=10).source == 'measured'


def test_a_real_flashcard_sitting_cuts_the_block_far_below_the_seed():
    est = te.estimate_minutes(4.7, OWNER_CARD_SECONDS, units_per_slot=10)
    assert est.source == 'measured' and est.n == 52
    assert est.minutes == pytest.approx(0.5, abs=0.01)     # the p75 card is 3 s: 10 cards = 0.5 min (the seed was 4.7)
    assert est.observed_minutes == pytest.approx(te.quantile(OWNER_CARD_SECONDS, 0.75) * 10 / 60, abs=1e-3)


def test_the_estimate_is_clamped_to_a_floor_and_a_multiple_of_the_seed():
    assert te.estimate_minutes(4.7, [0.01] * 500, units_per_slot=10).minutes == te.DEFAULT_FLOOR_MINUTES
    assert te.estimate_minutes(2.0, [3600] * 500).minutes <= 2.0 * te.DEFAULT_MAX_MULTIPLE_OF_SEED


# ---------------------------------------------------------------------------
# 2. the test account is never a sample
# ---------------------------------------------------------------------------

def test_is_test_account_by_id_and_by_email_domain():
    assert te.is_test_account(TEST_ACCOUNT_ID, excluded_ids=[TEST_ACCOUNT_ID])
    assert te.is_test_account(TEST_ACCOUNT_ID.upper(), excluded_ids=[TEST_ACCOUNT_ID])
    assert te.is_test_account('anyone', 'claude-test@testing-linguadojo.com')
    assert te.is_test_account('anyone', 'Second.Bot@Testing-LinguaDojo.com')       # a second test account too
    assert not te.is_test_account(OWNER_ID, 'jamesccmcb@gmail.com', excluded_ids=[TEST_ACCOUNT_ID])


@pytest.mark.parametrize('email', ['x@nottesting-linguadojo.com', 'x@testing-linguadojo.com.evil.io',
                                   'testing-linguadojo.com@gmail.com', 'no-at-sign', ''])
def test_lookalike_domains_are_not_excluded(email):
    assert not te.is_test_account('someone', email)


def test_env_names_the_test_account():
    assert te.excluded_ids_from_env({'TEST_USER_ID': f' {TEST_ACCOUNT_ID.upper()} '}) == {TEST_ACCOUNT_ID}
    assert te.excluded_ids_from_env({}) == set()


def test_test_account_rows_never_change_an_estimate():
    owner = [{'user_id': OWNER_ID, 'seconds': s} for s in OWNER_CARD_SECONDS]
    scripted = [{'user_id': TEST_ACCOUNT_ID, 'seconds': 1}] * 500             # a bot rating cards at 1 s each
    alone = te.usable_seconds(owner, excluded_ids=[TEST_ACCOUNT_ID])
    mixed = te.usable_seconds(owner + scripted, excluded_ids=[TEST_ACCOUNT_ID])
    assert mixed['seconds'] == alone['seconds']
    assert mixed['excluded_test_account'] == 500
    assert (te.estimate_minutes(4.7, mixed['seconds'], units_per_slot=10)
            == te.estimate_minutes(4.7, alone['seconds'], units_per_slot=10))
    # ...and without the exclusion the bot would have dragged the estimate down
    polluted = te.usable_seconds(owner + scripted)['seconds']
    assert te.estimate_minutes(4.7, polluted, units_per_slot=10).minutes < \
        te.estimate_minutes(4.7, alone['seconds'], units_per_slot=10).minutes


def test_a_test_account_is_found_by_email_even_when_its_id_is_unknown():
    rows = [{'user_id': 'u-bot', 'seconds': 1}] * 40 + [{'user_id': OWNER_ID, 'seconds': 3}] * 12
    out = te.usable_seconds(rows, email_by_user={'u-bot': 'bot@testing-linguadojo.com'})
    assert out['seconds'] == [3.0] * 12 and out['excluded_test_account'] == 40


def test_invalid_and_idle_rows_are_dropped_and_counted():
    rows = [{'user_id': OWNER_ID, 'seconds': v} for v in (5, 0, -3, None, 'x', 1e6, 7)]
    out = te.usable_seconds(rows, max_seconds=900)
    assert out['seconds'] == [5.0, 7.0] and out['dropped_invalid'] == 5


def test_the_audit_report_excludes_the_test_account_everywhere():
    ledger = (
        [{'user_id': OWNER_ID, 'kind': 'flashcard', 'source_table': 'flashcard_review', 'seconds': s}
         for s in OWNER_CARD_SECONDS]
        + [{'user_id': TEST_ACCOUNT_ID, 'kind': 'flashcard', 'source_table': 'flashcard_review', 'seconds': 1}] * 50
        + [{'user_id': OWNER_ID, 'kind': 'dual_translation', 'source_table': 'dt_submission', 'seconds': s}
           for s in (46, 32, 132, 79, 61, 59, 190, 59, 60, 58, 64)]
        + [{'user_id': TEST_ACCOUNT_ID, 'kind': 'dual_translation', 'source_table': 'dt_submission', 'seconds': 5}] * 30
        # repair sessions share the kind but are not translation slots
        + [{'user_id': OWNER_ID, 'kind': 'dual_translation', 'source_table': 'dt_repair_session', 'seconds': 30}] * 20
    )
    attempts = (
        [{'user_id': OWNER_ID, 'test_type_id': 1, 'duration_ms': 90_000 + 1000 * i} for i in range(12)]
        + [{'user_id': TEST_ACCOUNT_ID, 'test_type_id': 1, 'duration_ms': 10_000}] * 40
    )
    rows = {r['skill']: r for r in build_report(ledger, attempts, {1: 'listening'},
                                                 excluded_ids=[TEST_ACCOUNT_ID])}
    assert rows['flashcards']['n'] == 52 and rows['flashcards']['excluded_test_account'] == 50
    assert rows['dual_translation']['n'] == 11 and rows['dual_translation']['excluded_test_account'] == 30
    assert rows['listening']['n'] == 12 and rows['listening']['excluded_test_account'] == 40
    assert rows['listening']['p50_min'] == pytest.approx(1.5, abs=0.2)        # the owner's, not the bot's 10 s
    assert rows['flashcards']['seed_min'] == 4.7 and rows['flashcards']['proposed_min'] < 4.7


# ---------------------------------------------------------------------------
# 2b. the SQL draft and the existing nightly job exclude the test account
# ---------------------------------------------------------------------------

def _between(sql, start, end):
    i = sql.index(start)
    return sql[i:sql.index(end, i)]


def test_every_aggregation_in_the_draft_uses_the_exclusion_predicate():
    ledger_cte = _between(DRAFT, 'kept AS (', 'agg AS (')
    assert 'NOT public.is_time_estimate_excluded(r.user_id)' in ledger_cte
    exercises = _between(DRAFT, 'FROM public.exercise_attempts', 'GROUP BY exercise_type')
    tests = _between(DRAFT, 'FROM public.test_attempts ta', 'GROUP BY ta.test_type_id')
    assert 'NOT public.is_time_estimate_excluded(user_id)' in exercises
    assert 'NOT public.is_time_estimate_excluded(ta.user_id)' in tests


def test_the_test_account_is_seeded_and_the_domain_rule_is_in_the_predicate():
    assert TEST_ACCOUNT_ID in DRAFT
    assert "lower(u.email) LIKE '%@testing-linguadojo.com'" in DRAFT
    assert te.TEST_ACCOUNT_EMAIL_DOMAINS == ('testing-linguadojo.com',)


def test_the_patched_nightly_body_is_the_old_body_plus_exactly_the_two_predicates():
    def body(sql):
        return re.search(r'refresh_practice_time_estimates\(\)\s*RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER'
                         r'\s*SET search_path = public, pg_temp AS \$\$(.*?)\$\$;', sql, re.S).group(1)

    old, new = body(PHASE13).splitlines(), body(DRAFT).splitlines()
    added = [l.strip() for l in new if l not in old]
    removed = [l for l in old if l not in new]
    assert removed == []
    assert sorted(added) == ['AND NOT public.is_time_estimate_excluded(ta.user_id)',
                             'AND NOT public.is_time_estimate_excluded(user_id)']


# ---------------------------------------------------------------------------
# 3. SQL and Python agree on every constant
# ---------------------------------------------------------------------------

def test_seeds_units_and_caps_match_the_python_side():
    m = re.search(r"VALUES \('flashcards',\s+([\d.]+)::numeric,\s+(\d+), '(\w+)',\s+'(\w+)', (\d+)\),\s*"
                  r"\('dual_translation', ([\d.]+)::numeric,\s+(\d+), '(\w+)', '(\w+)',\s+(\d+)\)", DRAFT)
    assert m, 'cfg VALUES not found'
    fc_seed, fc_units, fc_kind, fc_src, fc_cap, dt_seed, dt_units, dt_kind, dt_src, dt_cap = m.groups()
    assert float(fc_seed) == Config.TEST_TYPE_MINUTES['flashcards']
    assert float(dt_seed) == Config.TEST_TYPE_MINUTES['dual_translation']
    assert int(fc_units) == _FLASHCARD_CARDS_PER_BLOCK == te.SURFACE_SOURCES['flashcards']['units_per_slot']
    assert int(dt_units) == te.SURFACE_SOURCES['dual_translation']['units_per_slot']
    assert (fc_kind, fc_src) == (te.SURFACE_SOURCES['flashcards']['kind'], te.SURFACE_SOURCES['flashcards']['source_table'])
    assert (dt_kind, dt_src) == (te.SURFACE_SOURCES['dual_translation']['kind'], te.SURFACE_SOURCES['dual_translation']['source_table'])
    assert int(fc_cap) == KIND_CAPS_SECONDS['flashcard']
    assert int(dt_cap) == KIND_CAPS_SECONDS['dual_translation']


def test_defaults_and_clamps_match_the_python_side():
    assert f"p_min_samples  int     DEFAULT {te.DEFAULT_MIN_SAMPLES}" in DRAFT
    assert 'p_prior_weight' not in DRAFT                   # no blending with the seed
    assert f"p_quantile     numeric DEFAULT {te.DEFAULT_QUANTILE}" in DRAFT
    assert f"v_floor        constant numeric := {te.DEFAULT_FLOOR_MINUTES}" in DRAFT
    assert f"v_max_multiple constant numeric := {te.DEFAULT_MAX_MULTIPLE_OF_SEED}" in DRAFT


# ---------------------------------------------------------------------------
# 4. prep only: nothing live uses any of it
# ---------------------------------------------------------------------------

def test_the_migration_redefines_only_the_one_arg_test_time_estimate_behind_a_drift_guard():
    assert 'NOT APPLIED' not in DRAFT.splitlines()[2]           # applied 2026-12-01 (header line 3 says so)
    assert 'APPLIED 2026-12-01' in DRAFT.splitlines()[2]
    assert 'FUNCTION public.test_time_estimate(p_skill text)' in DRAFT
    assert 'FUNCTION public.test_time_estimate(p_skill text, p_difficulty integer)' not in DRAFT
    assert '0662ba87686261988ba4b63e3d8fb581' in DRAFT                      # the live body it was built on
    assert 'GRANT' in DRAFT and 'ENABLE ROW LEVEL SECURITY' in DRAFT


def test_every_percentile_in_the_measured_refresh_is_cast_to_numeric():
    """percentile_cont returns double precision and round(double precision, int) does not exist: the first live
    run (2026-12-01) failed with exactly that, so each percentile that feeds a round() is cast ::numeric."""
    body = DRAFT.split('CREATE OR REPLACE FUNCTION public.refresh_measured_time_estimates(')[1] \
                .split('REVOKE ALL ON FUNCTION public.refresh_measured_time_estimates')[0]
    calls = re.findall(r'percentile_cont\([^)]*\)\s+WITHIN GROUP \(ORDER BY k\.seconds\) FROM kept k '
                       r'WHERE k\.skill = c\.skill\)(::numeric)? AS', body)
    assert len(calls) == 3 and all(calls)


def test_the_new_test_time_estimate_body_md5_in_the_header_is_the_real_one():
    import hashlib
    m = re.search(r'FUNCTION public\.test_time_estimate\(p_skill text\)\s*RETURNS numeric LANGUAGE sql STABLE AS \$\$(.*?)\$\$;',
                  DRAFT, re.S)
    assert hashlib.md5(m.group(1).encode()).hexdigest() in DRAFT, 'header md5 is stale: regenerate'


def test_the_sql_estimate_reads_the_measured_table_between_the_p50_and_the_seed():
    m = re.search(r'FUNCTION public\.test_time_estimate\(p_skill text\)\s*RETURNS numeric LANGUAGE sql STABLE AS \$\$(.*?)\$\$;',
                  DRAFT, re.S).group(1)
    assert m.index('dim_test_types') < m.index('surface_time_estimates') < m.index('CASE p_skill')


def test_the_estimator_module_itself_is_not_imported_by_live_code():
    """The planner reads the SQL-computed table; this module is the audit script's reference."""
    for path in ('services/study_plan_service.py', 'services/test_service.py', 'web/scheduler.py',
                 'routes/study_session.py', 'services/study_session/queue.py', 'app.py'):
        text = (REPO / path).read_text(encoding='utf-8')
        assert 'services.time_estimates' not in text and 'import time_estimates' not in text, path


def test_the_sql_estimate_is_the_measured_quantile_clamped_not_a_blend():
    fn = re.search(r'FUNCTION public\.refresh_measured_time_estimates\((.*?)END \$\$;', DRAFT, re.S).group(1)
    assert 'a.q_s * a.units_per_slot / 60.0' in fn
    assert 'a.n *' not in fn and 'prior' not in fn
    assert "'measured'" in fn and "'blended'" not in DRAFT
    assert "CHECK (source IN ('seed', 'measured'))" in DRAFT
