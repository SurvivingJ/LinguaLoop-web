"""Audit: how long things really take, against what the daily planner budgets (ADR-072, prep only).

READ-ONLY. Nothing is written and nothing here is wired into the planner; this prints, per skill, the
hand-set seed minutes, the measured p50 / p75 / p90, and the estimate the planner would use (the measured p75; the seed below 8 samples).

The dedicated test account is never a sample: it is excluded by user id (``TEST_USER_ID``, the
``time_estimate_excluded_users`` table once it exists) and by email domain (``@testing-linguadojo.com``),
and the report says how many rows that removed.

Env: SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, optional TEST_USER_ID.

Usage:
    python scripts/audit_time_estimates.py            # table
    python scripts/audit_time_estimates.py --json     # machine-readable
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Dict, Iterable, List, Mapping, Optional

try:
    from _common import admin_db, bootstrap, paginate
except ImportError:  # imported as scripts.<name>
    from scripts._common import admin_db, bootstrap, paginate

ROOT = bootstrap(log_level=None)

from config import Config  # noqa: E402
from services.attempt_timing import MAX_CREDITED_ATTEMPT_SECONDS  # noqa: E402
from services.time_estimates import (  # noqa: E402
    SURFACE_SOURCES,
    TEST_ACCOUNT_EMAIL_DOMAINS,
    estimate_minutes,
    excluded_ids_from_env,
    quantile,
    usable_seconds,
)

SURFACE_CAP_SECONDS = {'flashcards': 120, 'dual_translation': 900}   # the ledger's own per-kind clamps


def _minutes(seconds: List[float], q: float, units: float) -> Optional[float]:
    v = quantile(seconds, q)
    return None if v is None else round(v * units / 60.0, 3)


def _row(skill: str, seed: float, units: float, samples: Dict[str, Any]) -> Dict[str, Any]:
    secs = samples['seconds']
    est = estimate_minutes(seed, secs, units_per_slot=units)
    return {
        'skill': skill, 'seed_min': seed, 'n': len(secs),
        'p50_min': _minutes(secs, 0.5, units), 'p75_min': _minutes(secs, 0.75, units),
        'p90_min': _minutes(secs, 0.9, units),
        'proposed_min': est.minutes, 'source': est.source,
        'excluded_test_account': samples['excluded_test_account'],
        'dropped_invalid': samples['dropped_invalid'],
    }


def build_report(
    ledger_rows: Iterable[Mapping[str, Any]],
    test_attempt_rows: Iterable[Mapping[str, Any]],
    type_code_by_id: Mapping[Any, str],
    *,
    excluded_ids: Iterable[str] = (),
    email_by_user: Optional[Mapping[str, str]] = None,
    seeds: Optional[Mapping[str, float]] = None,
) -> List[Dict[str, Any]]:
    """One report row per planned skill. Pure: all inputs are already-fetched rows."""
    seeds = dict(Config.TEST_TYPE_MINUTES if seeds is None else seeds)
    excluded = list(excluded_ids)
    out: List[Dict[str, Any]] = []

    ledger = list(ledger_rows)
    for skill, src in SURFACE_SOURCES.items():
        rows = [r for r in ledger if r.get('kind') == src['kind'] and r.get('source_table') == src['source_table']]
        samples = usable_seconds(rows, excluded_ids=excluded, email_by_user=email_by_user,
                                 max_seconds=SURFACE_CAP_SECONDS[skill])
        out.append(_row(skill, float(seeds[skill]), src['units_per_slot'], samples))

    by_type: Dict[str, List[Dict[str, Any]]] = {}
    for r in test_attempt_rows:
        code = type_code_by_id.get(r.get('test_type_id'))
        ms = r.get('duration_ms')
        if code is None or ms is None:
            continue
        by_type.setdefault(code, []).append({'user_id': r.get('user_id'), 'seconds': float(ms) / 1000.0})
    for code in sorted(by_type):
        if code not in seeds or code in SURFACE_SOURCES:
            continue
        samples = usable_seconds(by_type[code], excluded_ids=excluded, email_by_user=email_by_user,
                                 max_seconds=MAX_CREDITED_ATTEMPT_SECONDS)
        out.append(_row(code, float(seeds[code]), 1, samples))
    return out


def _resolve_exclusions(db) -> Dict[str, Any]:
    """Test-account ids and emails: env, the exclusion table (once applied), and the email domain."""
    ids = set(excluded_ids_from_env())
    try:
        for r in db.table('time_estimate_excluded_users').select('user_id').execute().data or []:
            ids.add(str(r['user_id']).lower())
    except Exception:
        pass   # the table does not exist until the ADR-072 migration is applied
    emails: Dict[str, str] = {}
    for domain in TEST_ACCOUNT_EMAIL_DOMAINS:
        try:
            for r in db.table('users').select('id, email').ilike('email', f'%@{domain}').execute().data or []:
                emails[str(r['id']).lower()] = r['email']
                ids.add(str(r['id']).lower())
        except Exception:
            pass
    return {'ids': ids, 'emails': emails}


def fetch_and_report() -> Dict[str, Any]:
    db = admin_db()
    excl = _resolve_exclusions(db)
    ledger = list(paginate(lambda: db.table('study_time_ledger')
                           .select('id, user_id, kind, source_table, seconds')
                           .in_('kind', [s['kind'] for s in SURFACE_SOURCES.values()]).order('id')))
    types = {r['id']: r['type_code'] for r in db.table('dim_test_types').select('id, type_code').execute().data or []}
    attempts = list(paginate(lambda: db.table('test_attempts').select('id, user_id, test_type_id, duration_ms')
                             .gt('duration_ms', 0).order('id')))
    return {
        'rows': build_report(ledger, attempts, types, excluded_ids=excl['ids'], email_by_user=excl['emails']),
        'test_accounts_excluded': sorted(excl['ids']),
    }


def render(report: Dict[str, Any]) -> str:
    lines = ['skill              seed   n    p50    p75    p90   proposed  source   test-acct rows dropped',
             '-' * 92]
    f = lambda v: '   -  ' if v is None else f'{v:6.2f}'
    for r in report['rows']:
        lines.append(f"{r['skill']:<16} {r['seed_min']:5.1f} {r['n']:4d} {f(r['p50_min'])} {f(r['p75_min'])} {f(r['p90_min'])}"
                     f"   {r['proposed_min']:6.2f}   {r['source']:<7}  {r['excluded_test_account']}")
    lines.append('')
    lines.append(f"test accounts excluded: {len(report['test_accounts_excluded'])} "
                 f"({', '.join(report['test_accounts_excluded']) or 'none found'})")
    lines.append('minutes per budgeted slot: a flashcards slot is one 10-card block, a dual_translation slot one passage.')
    return '\n'.join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--json', action='store_true', help='print JSON instead of a table')
    args = parser.parse_args(argv)
    report = fetch_and_report()
    print(json.dumps(report, indent=2) if args.json else render(report))
    return 0


if __name__ == '__main__':
    sys.exit(main())
