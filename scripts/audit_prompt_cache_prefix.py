"""Read-only: how much of each active prompt template a provider can cache.

Provider prompt caching (OpenAI, Gemini, DeepSeek through OpenRouter) reuses
the longest byte-identical PREFIX of a request, from about 1,024 tokens. A
template whose first ``{placeholder}`` comes early has almost no shared prefix,
however long its fixed instructions are. This prints, for every active
``prompt_templates`` row:

    fixed_prefix_tok  tokens before the first placeholder (cacheable today)
    fixed_total_tok   tokens of fixed text overall (cacheable if every
                      placeholder moved to the end)
    gain_tok          the difference, when the reordered prefix would reach
                      the 1,024-token minimum

Token counts are estimates (CJK characters ~1 token, other text ~4 chars per
token). Nothing is written.

    python scripts/audit_prompt_cache_prefix.py [--min-gain 500] [--csv out.csv]
"""

from __future__ import annotations

import argparse
import csv
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PLACEHOLDER = re.compile(r'(?<!\{)\{[A-Za-z_][A-Za-z_0-9]*\}(?!\})')
CJK = re.compile(r'[぀-ヿ㐀-鿿豈-﫿가-힯]')
CACHE_MIN_TOKENS = 1024


def est_tokens(text: str) -> int:
    cjk = len(CJK.findall(text))
    return cjk + max(0, len(text) - cjk) // 4


def analyse(template: str) -> dict:
    first = PLACEHOLDER.search(template)
    prefix = template[: first.start()] if first else template
    fixed = PLACEHOLDER.sub('', template)
    p, f = est_tokens(prefix), est_tokens(fixed)
    gain = f - p if f >= CACHE_MIN_TOKENS else 0
    return {
        'n_placeholders': len(PLACEHOLDER.findall(template)),
        'fixed_prefix_tok': p,
        'fixed_total_tok': f,
        'cacheable_now': p >= CACHE_MIN_TOKENS,
        'gain_tok': gain,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--min-gain', type=int, default=0)
    ap.add_argument('--csv')
    args = ap.parse_args(argv)

    from services.supabase_factory import SupabaseFactory, get_supabase_admin
    SupabaseFactory.initialize(require_service_role=True)
    db = get_supabase_admin()
    rows, last = [], 0
    while True:
        page = (db.table('prompt_templates')
                .select('id, task_name, language_id, version, template_text')
                .eq('is_active', True).gt('id', last).order('id').limit(500)
                .execute().data or [])
        rows += page
        if len(page) < 500:
            break
        last = page[-1]['id']

    out = []
    for r in rows:
        a = analyse(r.get('template_text') or '')
        if a['gain_tok'] >= args.min_gain:
            out.append({k: r[k] for k in ('id', 'task_name', 'language_id', 'version')} | a)
    out.sort(key=lambda x: -x['gain_tok'])

    print(f"{'task_name':42} lang  prefix  fixed  gain  now")
    for r in out:
        print(f"{r['task_name'][:42]:42} {r['language_id'] or '-':>4} {r['fixed_prefix_tok']:7} "
              f"{r['fixed_total_tok']:6} {r['gain_tok']:5}  {'yes' if r['cacheable_now'] else 'no'}")
    print(f'\n{len(rows)} active templates; {sum(1 for r in out if r["gain_tok"])} would become '
          f'cacheable (>= {CACHE_MIN_TOKENS} tokens) with their placeholders moved to the end.')
    if args.csv:
        with open(args.csv, 'w', newline='', encoding='utf-8') as fh:
            w = csv.DictWriter(fh, fieldnames=list(out[0]) if out else ['id'])
            w.writeheader()
            w.writerows(out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
