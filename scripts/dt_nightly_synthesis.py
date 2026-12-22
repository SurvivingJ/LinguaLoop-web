#!/usr/bin/env python3
"""Dual Translation — run the nightly error synthesis by hand.

Command line over ``services.dual_translation.nightly_synthesis``, which the
in-app scheduler runs every night at 03:50 UTC: it groups the last ``2 x W``
days of ``dt_error_instance`` rows per learner, language pair and error type
and upserts ``dt_error_profile_entry``. No LLM calls. Idempotent.

Use it after a missed night, to rebuild one learner's profile, or to see what a
different window or promotion threshold would do.

Usage:
    python scripts/dt_nightly_synthesis.py                 # dry run
    python scripts/dt_nightly_synthesis.py --apply
    python scripts/dt_nightly_synthesis.py --user UUID [--window-days N] [--threshold N]
"""

try:
    from _common import admin_db, base_parser, bootstrap
except ImportError:  # run or imported as scripts.<name>
    from scripts._common import admin_db, base_parser, bootstrap

bootstrap()


from services.dual_translation import nightly_synthesis as job  # noqa: E402


def main(argv=None) -> int:
    parser = base_parser(description='Run the Dual Translation error synthesis once.')
    parser.add_argument('--window-days', type=int, default=job.DEFAULT_WINDOW_DAYS,
                        help='W: rolling window in days (default %(default)s)')
    parser.add_argument('--threshold', type=int, default=job.DEFAULT_THRESHOLD,
                        help='N: recurrences within W to promote (default %(default)s)')
    parser.add_argument('--user', dest='user_id', default=None,
                        help='restrict to a single user_id (uuid)')
    args = parser.parse_args(argv)
    job.run(admin_db(), window_days=args.window_days, threshold=args.threshold,
            user_id=args.user_id, dry_run=args.dry_run)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
