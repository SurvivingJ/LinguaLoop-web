"""Write the prompt texts (SRC) the gold set lacks, and paired cases for the v3 rule.

For each distinct gold reference, one model writes: a faithful prompt text; `omit` = the reference with one
detail left out, with a prompt text that never had the detail; `add` = the reference with one detail added,
with a prompt text that has it. A second call, which does not see how a case was made, reads prompt text and
translation and says what is missing or extra. A pair is kept only when all four readings come out as built.
"""
import json, os, sys
from concurrent.futures import ThreadPoolExecutor
from claude_call import ask

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
NAME = {'en': 'English', 'zh': 'Simplified Chinese', 'ja': 'Japanese'}
L1 = {'en': 'zh', 'zh': 'en', 'ja': 'en'}
MODEL = 'opus'
S = {'type': 'string'}


def obj(**props):
    return {'type': 'object', 'properties': props, 'required': list(props), 'additionalProperties': False}


BUILD = obj(src=S, omit=obj(detail=S, translation=S, src_without_detail=S),
            add=obj(detail=S, translation=S, src_with_detail=S))
CHECK = obj(missing={'type': 'array', 'items': S}, extra={'type': 'array', 'items': S})


def build(l2, ref):
    a, b = NAME[l2], NAME[L1[l2]]
    system = f"""You prepare test data for a translation grader. Learners read a passage in {b} and translate it into {a}. You get REF, the {a} reference.
Return:
- src: a natural {b} text that says exactly what REF says, sentence by sentence, nothing more and nothing less.
- omit: pick one detail of REF that carries meaning and can be left out so that the sentence stays correct and natural (a time, a place, a title or form of address, a degree, a describing word, a second item of a list). `translation` is REF with only that detail left out: change nothing else. `src_without_detail` is src with only that detail left out. `detail` is the {a} words.
- add: pick one small, plausible detail that REF does NOT say and that does not contradict it (for example an explicit subject, a place, a time, a describing word). `translation` is REF with only that detail added, correct and natural. `src_with_detail` is src with only that detail added. `detail` is the {a} words.
Use a different sentence for omit and add. Everything must be correct, natural {a} and {b}."""
    return ask(system, 'REF:\n' + ref, BUILD, MODEL)[0]


def check(l2, src, translation):
    a, b = NAME[l2], NAME[L1[l2]]
    system = f"""Compare a {b} source text (SRC) with its {a} translation (TRN). List under `missing` each piece of meaning SRC says and TRN leaves out, and under `extra` each piece of meaning TRN says and SRC does not. Ignore wording, style, and what the grammar or context of {a} makes plain. Empty lists when the translation is complete."""
    r = ask(system, f'SRC:\n{src}\n\nTRN:\n{translation}', CHECK, MODEL)[0]
    return r


def one(job):
    l2, i, ref = job
    b = build(l2, ref)
    pairs = {'omit_real': (b['src'], b['omit']['translation']), 'omit_blind': (b['omit']['src_without_detail'], b['omit']['translation']),
             'add_real': (b['src'], b['add']['translation']), 'add_blind': (b['add']['src_with_detail'], b['add']['translation']),
             'faithful': (b['src'], ref)}
    return {'l2': l2, 'n': i, 'reference': ref, 'built': b, 'checks': {k: check(l2, *v) for k, v in pairs.items()}}


def main():
    jobs = []
    for l2 in L1:
        items = [x for x in json.load(open(f'{ROOT}/tests/fixtures/dt_gold_v6/{l2}.json')) if '_v6_' not in x['id']]
        jobs += [(l2, i, r) for i, r in enumerate(dict.fromkeys(x['reference'] for x in items))]
    if len(sys.argv) > 1:
        jobs = jobs[:int(sys.argv[1])]
    with ThreadPoolExecutor(4) as ex:
        rows = list(ex.map(one, jobs))
    with open(f'{HERE}/built.json', 'w') as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    for r in rows:
        c = r['checks']
        print(r['l2'], r['n'], {k: (len(v['missing']), len(v['extra'])) for k, v in c.items()}, '|', r['built']['omit']['detail'], '|', r['built']['add']['detail'])


main()
