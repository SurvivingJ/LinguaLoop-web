#!/usr/bin/env python3
"""Check "pick the translation" questions and repair the unfair ones.

The nightly job does the same for up to 100 questions; this is for a backlog.
Both run services/translation_questions.py. A dry run checks and repairs but
stores nothing. ``--report`` writes one JSON line per question with its content
before and after, which is also the record to restore from.

Usage:
    python scripts/check_translation_questions.py --limit 10 --provider claude_cli
    python scripts/check_translation_questions.py --limit 1000 --provider claude_cli --workers 4 \
        --report data/translation_check.jsonl --apply
"""

import json
import logging
import os
import threading

try:
    from _common import admin_db, base_parser, bootstrap
except ImportError:  # run or imported as scripts.<name>
    from scripts._common import admin_db, base_parser, bootstrap

bootstrap()

from services import language_registry, translation_questions  # noqa: E402

logging.getLogger('httpx').setLevel(logging.WARNING)


def main():
    parser = base_parser(description=__doc__.splitlines()[0])
    parser.add_argument('--limit', type=int, default=10, help='most questions to check')
    parser.add_argument('--language', choices=language_registry.codes())
    parser.add_argument('--workers', type=int, default=1, help='words checked at once')
    parser.add_argument('--provider', choices=['openrouter', 'claude_cli'],
                        help='use this provider for every model call of the run')
    parser.add_argument('--retry-unrepaired', action='store_true',
                        help='also take questions an earlier run could not repair')
    parser.add_argument('--report', help='write before and after for each question to this file')
    args = parser.parse_args()
    if args.provider:
        os.environ['LLM_FORCE_PROVIDER'] = args.provider

    report = open(args.report, 'a', encoding='utf-8') if args.report else None
    lock = threading.Lock()

    def record(row, result):
        with lock:
            print(f"{row['id']} {result.outcome} {' '.join(result.faults)}", flush=True)
            if report:
                report.write(json.dumps({
                    'id': row['id'], 'sense_id': row['word_sense_id'], 'outcome': result.outcome,
                    'faults': result.faults, 'before': row['content'], 'after': result.content,
                }, ensure_ascii=False) + '\n')
                report.flush()

    try:
        summary = translation_questions.run(
            admin_db(), limit=args.limit, workers=args.workers, apply=args.apply,
            language_id=language_registry.id_of(args.language) if args.language else None,
            retry_unrepaired=args.retry_unrepaired, on_result=record)
    finally:
        if report:
            report.close()
    print(json.dumps({'applied': args.apply, **summary}, ensure_ascii=False, sort_keys=True))
    return 1 if summary.get('model_unavailable') else 0


if __name__ == '__main__':
    raise SystemExit(main())
