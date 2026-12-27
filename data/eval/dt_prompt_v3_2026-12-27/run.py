"""Grade the sets through a tree's own production code, with `claude -p` as the model.

    python run.py TREE LABEL MODEL SET SHARD/N      # SET: gold | heavy | moderate | pairs
TREE is a checkout: the current one (v3) or one from before ADR-091 (v2). The production prompt, schema,
severity rule and decoding of openai/gpt-6-luna are used; only the call itself is replaced. Reads the live rubric,
writes nothing to the database.
"""
import inspect, json, logging, os, sys

TREE, LABEL, MODEL, SET, SHARD = sys.argv[1:6]
HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
sys.path[:0] = [TREE, HERE]
logging.disable(logging.INFO)
from config import Config  # noqa: E402
Config.DT_SINGLE_CALL_MODEL, Config.DT_SINGLE_CALL_FALLBACK_MODEL = 'openai/gpt-6-luna', ''
from claude_call import ask  # noqa: E402
from services.dimension_service import DimensionService  # noqa: E402
from services.dual_translation import grader_cascade as gc, single_call_grader as scg  # noqa: E402
from services.supabase_factory import SupabaseFactory, get_supabase_admin  # noqa: E402
assert os.path.abspath(scg.__file__).startswith(os.path.abspath(TREE)), scg.__file__

L1 = {'en': 'zh', 'zh': 'en', 'ja': 'en'}
AGE = {'en': 3, 'zh': 6, 'ja': 3}
RAW = {}


def call(slug, system, user, *, schema, **_):
    out, env = ask(system, user, schema['schema'], MODEL)
    RAW['out'] = out
    u = env.get('usage') or {}
    return {'content': json.dumps(out, ensure_ascii=False), 'tokens_in': u.get('input_tokens'), 'tokens_out': u.get('output_tokens'),
            'cached_tokens': None, 'reasoning_tokens': None, 'cost_usd': None,
            'latency_s': (env.get('duration_ms') or 0) / 1000, 'provider': 'claude-cli', 'finish_reason': 'stop'}


scg.call_structured, scg._log_call = call, (lambda *a, **k: None)


def items():
    built = json.load(open(f'{HERE}/built.json'))
    src = {(b['l2'], b['reference']): b['built']['src'] for b in built}
    if SET == 'gold':
        for l2 in L1:
            for it in json.load(open(f'{REPO}/tests/fixtures/dt_gold_v6/{l2}.json')):
                if '_v6_' not in it['id']:
                    yield l2, it, src[l2, it['reference']]
    elif SET in ('heavy', 'moderate'):
        for line in open(f'{REPO}/data/eval/dt_decision_2026-11-14/track_e/stress_set.jsonl'):
            it = json.loads(line)
            if it['level'] == SET:
                yield it['lang'], it, src[it['lang'], it['reference']]
    else:
        for it in json.load(open(f'{HERE}/pairs.json')):
            yield it['l2'], it, it['src']


def main():
    SupabaseFactory.initialize(); db = get_supabase_admin(); DimensionService.initialize(db)
    has_src = 'source_text' in inspect.signature(gc.grade_submission).parameters
    i, n = map(int, SHARD.split('/'))
    path = f'{HERE}/{LABEL}_{SET}_{i}.jsonl'
    done = {json.loads(x)['id'] for x in open(path)} if os.path.exists(path) else set()
    for k, (l2, it, src) in enumerate(items()):
        if k % n != i or it['id'] in done:
            continue
        RAW.clear()
        c = gc.grade_submission(
            db, passage_id=it.get('source_passage_id') or 0, gold_l2=it['reference'], reproduction=it['reproduction'],
            l2_language_id=DimensionService.get_language_id(l2, supabase_client=db),
            l1_language_id=DimensionService.get_language_id(L1[l2], supabase_client=db),
            age_tier=AGE[l2], max_tier='tier2', **({'source_text': src} if has_src else {}))
        with open(path, 'a') as f:
            f.write(json.dumps({'id': it['id'], 'l2': l2, 'kind': it['kind'], 'scores': c.get('scores'), 'overall_band': c.get('overall_band'),
                                'errors': c.get('errors'), 'grader_trace': c.get('grader_trace'), 'raw': RAW.get('out')}, ensure_ascii=False) + '\n')


main()
