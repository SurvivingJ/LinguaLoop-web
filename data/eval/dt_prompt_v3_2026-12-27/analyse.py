"""Score the runs. No model calls.   python analyse.py MODEL"""
import glob, importlib.util, json, os, sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
E = f'{REPO}/data/eval/dt_decision_2026-11-14'
spec = importlib.util.spec_from_file_location('score', f'{E}/prod_check/v2/score.py')
score = importlib.util.module_from_spec(spec); spec.loader.exec_module(score)
MODEL = sys.argv[1]


def load(label, name):
    return [json.loads(x) for f in sorted(glob.glob(f'{HERE}/{label}_{MODEL}_{name}_*.jsonl')) for x in open(f)]


gold = {it['id']: it for l in ('en', 'zh', 'ja') for it in json.load(open(f'{REPO}/tests/fixtures/dt_gold_v6/{l}.json'))}
heavy = {it['id']: it for it in map(json.loads, open(f'{E}/track_e/stress_set.jsonl'))}
pairs = {it['id']: it for it in json.load(open(f'{HERE}/pairs.json'))}
for name, items in (('gold', gold), ('heavy', heavy), ('moderate', heavy)):
    print('==', name)
    for label in ('v2', 'v3', 'v4'):
        ps = [(r, items[r['id']], r['l2']) for r in load(label, name)]
        if not ps:
            continue
        m = score.summarise(ps); p = m['pooled']
        line = {'n': len(ps), 'P': p['P'], 'R': p['R'], 'tp_fp_fn': p['tp_fp_fn'], 'clean': p['clean_items_flagged'], 'band_exact': p['overall_band']['exact'],
                'band_n': p['overall_band']['n'], 'band_qwk': p['overall_band']['qwk'], 'dropped': {k: v for k, v in p['dropped'].items() if v}, 'paths': p['paths'],
                'qwk': {l: m[l]['qwk'] for l in ('en', 'zh', 'ja') if l in m}}
        if name != 'gold':
            c, _ = score.sentence_flags(ps); line['clean_paraphrased'] = c.get('clean_para')
        print(label, json.dumps(line, ensure_ascii=False))
print('== pairs')
for label in ('v2', 'v3', 'v4'):
    t = defaultdict(Counter)
    for r in load(label, 'pairs'):
        it = pairs[r['id']]; raw = [e['type'] for e in (r['raw'] or {}).get('errors', [])]
        want = {'omit': 'omission', 'add': 'addition'}[it['kind'].split('_')[0]]
        k = it['kind']; t[k]['n'] += 1
        t[k]['flagged'] += bool(r['errors']); t[k]['flagged_as_type'] += any(e['subtype'] == want for e in r['errors'])
        t[k]['model_said'] += bool(raw); t[k]['check_dropped'] += ((r['grader_trace'].get('single_call') or {}).get('dropped') or {}).get('outside_source', 0)
    for k in sorted(t):
        print(label, k, dict(t[k]))
