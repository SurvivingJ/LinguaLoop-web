"""Conjugate Korean verbs and adjectives (standard Seoul Korean).

A small rule-based conjugator used to build the Korean language pack
(data/language_packs/ko/conjugation). No database, no network, no model.

    python3 scripts/korean_conjugator.py 춥다 듣다 모르다 --pos adjective verb verb
    python3 scripts/korean_conjugator.py 먹다 --form past_polite
    python3 scripts/korean_conjugator.py --check      the stored files against the rules

`forms(lemma, pos)` returns every form in FORMS that the word has. `stem_class`
names the pattern (regular, ㅂ, ㄷ, ㅅ, 르, 러, 으, 우, ㄹ, ㅎ, 하다, 시다). A few
words are spelled alike and conjugate differently (걷다 walk or roll up, 묻다
ask or bury, 굽다 grill or bend, 이르다 early or reach): pass `cls` to choose.
"""
import argparse
import json
import os
import sys
import unicodedata

PACK = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'language_packs', 'ko', 'conjugation')

L = 'ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ'
V = 'ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ'
T = ['', *'ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ']

D_IRREGULAR = ('듣다', '걷다', '묻다', '싣다', '깨닫다', '일컫다', '긷다')
S_IRREGULAR = ('낫다', '짓다', '붓다', '잇다', '젓다', '긋다')
B_REGULAR = ('입다', '잡다', '씹다', '집다', '좁다', '접다', '뽑다', '업다', '꼽다', '뵙다', '꼬집다', '헤집다', '수줍다')
B_WITH_O = ('돕다', '곱다')
H_REGULAR = ('좋다', '놓다', '넣다', '낳다', '쌓다', '닿다', '찧다', '빻다', '땋다')
EU_NOT_REU = ('따르다', '치르다', '들르다', '우러르다')
REO = ('푸르다',)
U_DROP = ('푸다',)
SI = ('계시다', '드시다', '주무시다', '잡수시다', '하시다', '가시다', '으시다')
# single-syllable ㅣ stems that stay open before 어 (피어요, 비어요)
OPEN_I = ('피다', '비다', '기다', '시다')
# 그러다 and its kind: 그래요, 그랬어요
EO_REGULAR = ('그러', '이러', '저러', '어쩌')
# short forms that are only used before a consonant
NO_VOWEL_FORMS = {'갖다': '가지다', '머물다': '머무르다', '뵙다': '뵈다', '서툴다': '서투르다', '서둘다': '서두르다', '내딛다': '내디디다'}

FORMS = {
    'polite': 'present, polite (-아요/-어요)',
    'casual': 'present, casual (-아/-어)',
    'formal': 'present, formal (-ㅂ니다/-습니다)',
    'plain': 'present, plain written (-ㄴ다/-는다/-다)',
    'past_polite': 'past, polite (-았어요/-었어요)',
    'past_formal': 'past, formal (-았습니다/-었습니다)',
    'past_plain': 'past, plain written (-았다/-었다)',
    'future_polite': 'plan or prediction (-(으)ㄹ 거예요)',
    'honorific_polite': 'present, honorific (-(으)세요)',
    'honorific_past': 'past, honorific (-(으)셨어요)',
    'modifier_present': 'before a noun, present (-는 or -(으)ㄴ)',
    'modifier_past': 'before a noun, past (-(으)ㄴ)',
    'modifier_future': 'before a noun, future (-(으)ㄹ)',
    'and': 'and (-고)',
    'but': 'but (-지만)',
    'so': 'so, because (-아서/-어서)',
    'since': 'since, because (-(으)니까)',
    'if': 'if, when (-(으)면)',
    'background': 'background (-는데/-(으)ㄴ데)',
    'must': 'must (-아야/-어야)',
    'even_if': 'even if (-아도/-어도)',
    'while': 'while (-(으)면서)',
    'in_order_to': 'in order to (-(으)려고)',
    'shall': 'shall we (-(으)ㄹ까요)',
    'reported': 'reported (-ㄴ다고/-는다고/-다고)',
    'whether': 'whether, what (-는지/-(으)ㄴ지)',
    'formal_since': 'written reason (-(으)므로)',
    'formal_but': 'written but (-(으)나)',
    'noun_form': 'noun form (-(으)ㅁ)',
}


def split(ch):
    n = ord(ch) - 0xAC00
    return L[n // 588], V[n % 588 // 28], T[n % 28]


def join(l, v, t=''):
    return chr(0xAC00 + L.index(l) * 588 + V.index(v) * 28 + T.index(t))


def stem_class(lemma, pos='verb'):
    w = lemma.split()[-1]
    st = w[:-1]
    if w == '하다' or w.endswith('하다'):
        return '하다'
    if any(w.endswith(x) for x in SI):
        return '시다'
    l, v, t = split(st[-1])
    ends = lambda group: any(w.endswith(x) for x in group)
    if t == 'ㅂ' and not ends(B_REGULAR):
        return 'ㅂ'
    if t == 'ㄷ' and ends(D_IRREGULAR):
        return 'ㄷ'
    if t == 'ㅅ' and ends(S_IRREGULAR):
        return 'ㅅ'
    if t == 'ㄹ':
        return 'ㄹ'
    if t == 'ㅎ' and pos == 'adjective' and not ends(H_REGULAR):
        return 'ㅎ'
    if w in U_DROP:
        return '우'
    if v == 'ㅡ' and not t:
        if ends(REO):
            return '러'
        if l == 'ㄹ' and not ends(EU_NOT_REU):
            return '르'
        return '으'
    return 'regular'


def _bright(v):
    return v in 'ㅏㅑㅗ'


def infinitive(st, cls, open_i=False):
    """The -아/-어 form without anything after it: 가, 먹어, 추워, 몰라."""
    head, last = st[:-1], st[-1]
    l, v, t = split(last)
    if cls == '하다':
        return head + '해'
    if st in EO_REGULAR:
        return head + ('째' if last == '쩌' else '래')
    if cls == '시다':
        return head + join(l, 'ㅕ')
    if cls == 'ㅂ':
        o = any((st + '다').endswith(x) for x in B_WITH_O)
        return head + join(l, v) + ('와' if o else '워')
    if cls == 'ㄷ':
        return head + join(l, v, 'ㄹ') + ('아' if _bright(v) else '어')
    if cls == 'ㅅ':
        return head + join(l, v) + ('아' if _bright(v) else '어')
    if cls == '러':
        return st + '러'
    if cls == '르':
        pl, pv, _ = split(head[-1])
        return head[:-1] + join(pl, pv, 'ㄹ') + ('라' if _bright(pv) else '러')
    if cls == '우':
        return head + join(l, 'ㅓ')
    if cls == '으':
        if not head:
            return join(l, 'ㅓ')
        return head + join(l, 'ㅏ' if _bright(split(head[-1])[1]) else 'ㅓ')
    if cls == 'ㅎ':
        if v in 'ㅑㅕ' or last == '얗':
            return head + join(l, 'ㅒ')
        return head + join(l, 'ㅐ')
    if t:
        return st + ('아' if _bright(v) else '어')
    if v in 'ㅏㅐㅓㅔㅕㅖ':
        return st
    if v == 'ㅣ':
        return st + '어' if open_i else head + join(l, 'ㅕ')
    joined = {'ㅗ': 'ㅘ', 'ㅜ': 'ㅝ', 'ㅚ': 'ㅙ'}.get(v)
    return head + join(l, joined) if joined else st + '어'


def with_eu(st, cls, ending):
    """Add an ending that starts with (으), written here with the 으: 으면, 은, 을, 읍니다."""
    head, last = st[:-1], st[-1]
    l, v, t = split(last)
    if cls == 'ㅂ':
        st, t = head + join(l, v) + '우', ''
    elif cls == 'ㄷ':
        return head + join(l, v, 'ㄹ') + ending
    elif cls == 'ㅅ':
        return head + join(l, v) + ending
    elif cls == 'ㅎ':
        st, t = head + join(l, v), ''
    elif cls == 'ㄹ':
        first = ending[0]
        fin = split(first)[2]
        rest = ending[1:]
        if fin == 'ㄹ':
            return st + rest
        if fin == 'ㅁ':
            return head + join(l, v, 'ㄻ') + rest
        if fin:
            return head + join(l, v, fin) + rest
        if rest[0] in '니세셨시':
            return head + join(l, v) + rest
        return st + rest
    if t:
        return st + ending
    fin = split(ending[0])[2]
    h, (a, b, _) = st[:-1], split(st[-1])
    return h + join(a, b, fin) + ending[1:]


def _before_n(st, cls):
    if cls == 'ㄹ':
        l, v, _ = split(st[-1])
        return st[:-1] + join(l, v)
    return st


def forms(lemma, pos='verb', cls=None):
    lemma = unicodedata.normalize('NFC', lemma)
    pre, w = lemma.rpartition(' ')[0], lemma.split()[-1]
    pre = pre + ' ' if pre else ''
    adj = pos == 'adjective'
    iss = w.endswith(('있다', '없다'))
    cls = cls or stem_class(w, pos)
    st = w[:-1]
    if w == '아니다':
        inf, polite = '아니어', '아니에요'
    else:
        inf = infinitive(st, cls, open_i=w in OPEN_I)
        polite = None
    past = inf[:-1] + join(*split(inf[-1])[:2], 'ㅆ')
    if cls == '하다':
        past = st[:-1] + '했'
    eu = lambda e: with_eu(st, cls, e)
    n = _before_n(st, cls)
    has_t = bool(split(st[-1])[2]) and cls != 'ㄹ'
    now = (n + '는') if (not adj or iss) else eu('은')
    out = {
        'polite': polite or (st[:-1] + '세요' if cls == '시다' else inf + '요'),
        'casual': '아니야' if w == '아니다' else inf,
        'formal': st + '습니다' if has_t else eu('읍니다'),
        'plain': w if (adj or iss) else (st + '는다' if has_t else eu('은다')),
        'past_polite': past + '어요',
        'past_formal': past + '습니다',
        'past_plain': past + '다',
        'future_polite': eu('을') + ' 거예요',
        'honorific_polite': st[:-1] + '세요' if cls == '시다' else eu('으세요'),
        'honorific_past': past + '어요' if cls == '시다' else eu('으셨어요'),
        'modifier_present': now,
        'modifier_past': None if adj else eu('은'),
        'modifier_future': eu('을'),
        'and': st + '고',
        'but': st + '지만',
        'so': inf + '서',
        'since': eu('으니까'),
        'if': eu('으면'),
        'background': n + '는데' if (not adj or iss) else eu('은데'),
        'must': inf + '야',
        'even_if': inf + '도',
        'while': eu('으면서'),
        'in_order_to': None if adj else eu('으려고'),
        'shall': eu('을까요'),
        'reported': (w if (adj or iss) else (st + '는다' if has_t else eu('은다'))) + '고',
        'whether': n + '는지' if (not adj or iss) else eu('은지'),
        'formal_since': eu('으므로'),
        'formal_but': eu('으나'),
        'noun_form': eu('음'),
    }
    if w == '아니다':
        out['reported'] = '아니라고'
    if w in NO_VOWEL_FORMS:
        full = forms(NO_VOWEL_FORMS[w], pos)
        vowel = {'polite', 'casual', 'past_polite', 'past_formal', 'past_plain', 'so', 'must', 'even_if'}
        if cls != 'ㄹ':
            vowel = set(FORMS) - {'formal', 'plain', 'and', 'but', 'modifier_present', 'background', 'reported', 'whether'}
        for k in vowel:
            out[k] = full[k]
    return {k: pre + v for k, v in out.items() if v}


def rows(name):
    with open(os.path.join(PACK, name), encoding='utf-8') as fh:
        return [json.loads(line) for line in fh if line.strip()]


def problems():
    """stored verb table, sentences and plan against the rules"""
    errs, table = [], {}
    for r in rows('verbs.jsonl'):
        key = (r['lemma'], r['pos'], r['stem_class'])
        if key in table:
            errs.append(f'{key}: twice')
        table[key] = r
        if r['forms'] != forms(r['lemma'], r['pos'], r['stem_class']):
            errs.append(f'{key}: forms differ from the rules')
    sets, seen = {}, set()
    for x in rows('sentences.jsonl'):
        i = x['id']
        sets[x['set']] = sets.get(x['set'], 0) + 1
        if i in seen:
            errs.append(f'{i}: id twice')
        seen.add(i)
        if x['q'].count('___') != 1 or x['q'].replace('___', x['answer']) != x['tl']:
            errs.append(f'{i}: blank, answer and finished sentence do not fit')
        if x['opts'][x['a']] != x['answer'] or len(set(x['opts'])) != len(x['opts']) or len(x['opts']) < 3:
            errs.append(f'{i}: options')
        if set(x['accept']) & set(x['opts']):
            errs.append(f'{i}: an accepted answer is also a wrong option')
        r = table.get((x['verb'], x['pos'], x['stem_class']))
        if not r:
            errs.append(f"{i}: {x['verb']} is not in verbs.jsonl")
        elif r['forms'].get(x['form']) != x['answer']:
            errs.append(f"{i}: {x['answer']} is not the {x['form']} of {x['verb']}")
    with open(os.path.join(PACK, 'plan.json'), encoding='utf-8') as fh:
        plan = json.load(fh)
    if {s['key']: s['items'] for s in plan['sentence_sets']} != sets:
        errs.append('plan.json: sentence sets differ from sentences.jsonl')
    known = {k[0] for k in table}
    for d in plan['form_drills']:
        errs += [f"{d['key']}: {w} is not in verbs.jsonl" for w in d['verbs'] if w not in known]
    return errs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('lemma', nargs='*')
    ap.add_argument('--check', action='store_true', help='recompute the stored files; exits 1 on a difference')
    ap.add_argument('--pos', nargs='*', default=[], help='verb or adjective, one per word (default verb)')
    ap.add_argument('--form', choices=sorted(FORMS))
    a = ap.parse_args()
    if a.check:
        errs = problems()
        print('\n'.join(errs) or f'OK: {len(rows("verbs.jsonl"))} verbs, {len(rows("sentences.jsonl"))} sentences')
        return 1 if errs else 0
    for i, w in enumerate(a.lemma):
        pos = a.pos[i] if i < len(a.pos) else 'verb'
        f = forms(w, pos)
        print(json.dumps({'lemma': w, 'class': stem_class(w, pos), **({a.form: f.get(a.form)} if a.form else f)}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
