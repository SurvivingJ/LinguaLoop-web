"""Spanish verb forms by rule: the source of data/language_packs/es/conjugation/verbs.jsonl.

    python scripts/spanish_conjugator.py pedir levantarse   print the forms
    python scripts/spanish_conjugator.py --check            verbs.jsonl against the rules, sentences.jsonl for shape

The rules were written for the pack. Persons run yo, tú, él, nosotros, vosotros,
ellos (usted and ustedes take the él and ellos forms); the imperative runs tú,
usted, nosotros, vosotros, ustedes, and a negative order is no plus the present
subjunctive. The imperfect subjunctive is stored in -ra; `se_form` gives the
-se twin. Spelling follows the 2010 Ortografía of the academies: rio, guio, hui
without an accent. Voseo is not covered. Before the table was stored its forms
were compared with two other conjugators: see
wiki/evaluations/spanish-pack-plan-2026-12-27.md.

A verb with a vowel change needs a line in CHANGE and an irregular one an entry
in IRR; without one it is conjugated as a regular verb of its ending, so check
any verb you add in a dictionary.
"""

import json
import os
import re
import sys

PERSONS = ['yo', 'tú', 'él', 'nosotros', 'vosotros', 'ellos']
CLITICS = ['me', 'te', 'se', 'nos', 'os', 'se']

# stressed vowel of the stem -> what it becomes; the -ir verbs also raise e to i and o to u without stress
CHANGE = {
    'ie': (
        'acertar alentar apretar arrendar asentar atravesar calentar cerrar comenzar confesar desalentar desconcertar descalentar despertar desterrar empezar encerrar '
        'encomendar enterrar fregar gobernar helar invernar manifestar merendar negar nevar pensar plegar desplegar quebrar recomendar regar renegar '
        'restregar segar sembrar sentar serrar sosegar temblar tentar tropezar ascender atender defender descender encender entender extender perder '
        'tender trascender verter advertir arrepentirse asentir consentir convertir digerir discernir disentir divertir herir hervir inferir ingerir '
        'interferir invertir mentir desmentir pervertir preferir referir requerir revertir sentir presentir sugerir transferir adherir concernir adquirir inquirir'
    ).split(),
    'ue': (
        'acordar acostar almorzar apostar aprobar avergonzar colar colgar comprobar concordar consolar contar costar degollar demostrar '
        'desaprobar descolgar descontar desconsolar encontrar esforzar forzar mostrar poblar repoblar despoblar probar recordar reforzar renovar reprobar '
        'rodar rogar soldar soltar sonar soñar tostar volar volcar recostar resonar descollar jugar cocer escocer demoler doler llover moler morder mover '
        'conmover promover remover torcer retorcer retorcerse soler volver devolver envolver revolver resolver disolver absolver desenvolver oler dormir morir'
    ).split(),
    'i': (
        'competir concebir conseguir corregir derretir despedir elegir expedir gemir impedir investir medir pedir perseguir proseguir regir rendir '
        'reñir repetir seguir servir teñir ceñir vestir desvestir revestir embestir henchir constreñir reír sonreír freír erguir'
    ).split(),
}
CH = {v: k for k, L in CHANGE.items() for v in L}
# the i or u that ends (or sits in) the stem takes the stress and an accent
HIATUS_IAR = (
    'enviar reenviar criar fiar confiar desconfiar desafiar guiar liar aliar ampliar enfriar esquiar espiar expiar extraviar fotografiar rociar vaciar variar '
    'desviar contrariar resfriar averiar piar arriar ansiar hastiar telegrafiar porfiar inventariar paliar'
).split()
HIATUS_UAR = 'actuar acentuar atenuar continuar efectuar evaluar devaluar graduar habituar insinuar perpetuar puntuar situar tatuar fluctuar infatuar interactuar'.split()
HIATUS_IN = {'aislar': 'aísl', 'reunir': 'reún', 'prohibir': 'prohíb', 'ahumar': 'ahúm', 'aullar': 'aúll', 'maullar': 'maúll', 'aunar': 'aún', 'rehusar': 'rehús', 'enraizar': 'enraíz'}
PP = {'abrir': 'abierto', 'cubrir': 'cubierto', 'escribir': 'escrito', 'scribir': 'scrito', 'imprimir': 'impreso', 'morir': 'muerto', 'romper': 'roto', 'freír': 'frito', 'proveer': 'provisto'}
VOWELS = 'aeiouáéíóúü'


def V(**k):
    return k


# pres: yo form or six forms; pret: stem of the strong preterite, or six forms; fut: stem; subj: stem or six forms;
# imp: tú; pp; ger; impf: six forms
IRR = {
    'ser': V(pres='soy eres es somos sois son', pret='fui fuiste fue fuimos fuisteis fueron', subj='se', imp='sé', impf='era eras era éramos erais eran'),
    'ir': V(pres='voy vas va vamos vais van', pret='fui fuiste fue fuimos fuisteis fueron', subj='vay', imp='ve', impf='iba ibas iba íbamos ibais iban', ger='yendo', pp='ido'),
    'haber': V(pres='he has ha hemos habéis han', pret='hub', fut='habr', subj='hay', imp=''),
    'estar': V(pres='estoy estás está estamos estáis están', pret='estuv', subj='esté estés esté estemos estéis estén', imp='está'),
    'dar': V(pres='doy das da damos dais dan', pret='di diste dio dimos disteis dieron', subj='dé des dé demos deis den', imp='da'),
    'ver': V(pres='veo ves ve vemos veis ven', pret='vi viste vio vimos visteis vieron', subj='ve', impf='veía veías veía veíamos veíais veían', pp='visto'),
    'tener': V(pres='tengo', change='ie', pret='tuv', fut='tendr', imp='ten'),
    'venir': V(pres='vengo', change='ie', pret='vin', fut='vendr', imp='ven', ger='viniendo'),
    'poner': V(pres='pongo', pret='pus', fut='pondr', imp='pon', pp='puesto'),
    'salir': V(pres='salgo', fut='saldr', imp='sal'),
    'valer': V(pres='valgo', fut='valdr'),
    'hacer': V(pres='hago', pret='hic', fut='har', imp='haz', pp='hecho'),
    'decir': V(pres='digo', change='i', pret='dij', fut='dir', imp='di', pp='dicho', ger='diciendo'),
    'traer': V(pres='traigo', pret='traj'),
    'caer': V(pres='caigo'),
    'oír': V(pres='oigo oyes oye oímos oís oyen', imp='oye'),
    'poder': V(change='ue', pret='pud', fut='podr', ger='pudiendo', imp=''),
    'querer': V(change='ie', pret='quis', fut='querr'),
    'saber': V(pres='sé', pret='sup', fut='sabr', subj='sep'),
    'caber': V(pres='quepo', pret='cup', fut='cabr'),
    'andar': V(pret='anduv'),
    'jugar': V(change='ue'),
    'erguir': V(pres='yergo yergues yergue erguimos erguís yerguen', subj='yerga yergas yerga irgamos irgáis yergan', imp='yergue'),
    'pudrir': V(pp='podrido'),
    'satisfacer': V(pres='satisfago', pret='satisfic', fut='satisfar', imp='satisfaz', pp='satisfecho'),
}
# compounds conjugated like the verb they contain (their tú order takes an accent: mantén, supón)
HEADS = 'tener venir poner hacer decir traer caer oír valer ver'.split()
LIKE = {
    v: h
    for h, L in {
        'tener': 'mantener obtener contener detener retener sostener entretener abstener atener',
        'venir': 'convenir intervenir prevenir provenir',
        'poner': 'componer descomponer disponer exponer imponer oponer proponer reponer suponer posponer anteponer sobreponer contraponer',
        'hacer': 'deshacer rehacer',
        'decir': 'contradecir predecir bendecir maldecir desdecir',
        'traer': 'atraer contraer distraer extraer sustraer retraer',
        'caer': 'decaer recaer',
        'valer': 'equivaler prevaler',
        'ver': 'prever entrever',
        'salir': 'sobresalir',
    }.items()
    for v in L.split()
}
ONLY_3SG = 'llover nevar amanecer anochecer atardecer haber_hay'.split()
ONLY_3 = 'ocurrir suceder acontecer concernir atañer urgir'.split()
AR, ER = ('o as a amos áis an'.split(), 'e es e emos éis en'.split()), ('o es e emos éis en'.split(), 'a as a amos áis an'.split())


def base(v):
    """the plain infinitive and True when the verb is reflexive"""
    return (v[:-2], True) if v.endswith(('arse', 'erse', 'irse', 'írse')) else (v, False)


def entry(b):
    if b in IRR:
        return dict(IRR[b])
    if b not in LIKE:
        return {}
    h = LIKE[b]
    p = b[: -len(h)]
    e = {}
    for k, x in IRR[h].items():
        e[k] = x if k == 'change' else ' '.join(p + y for y in x.split())
    if h in ('tener', 'venir', 'poner'):
        e['imp'] = {'ten': 'tén', 'ven': 'vén', 'pon': 'pón'}[IRR[h]['imp']].join([p, ''])
    if h == 'decir':
        e['imp'] = p + 'dice'
        if b in ('bendecir', 'maldecir'):
            e['fut'], e['pp'] = b, b[:-2] + 'ido'
        if b == 'predecir':
            e['fut'] = b
    if h == 'ver':
        for k, a, z in (('pres', 'ves', 'vés'), ('pres', 've', 'vé'), ('pres', 'ven', 'vén')):
            e[k] = ' '.join(p + z if y == p + a else y for y in e[k].split())
        e['pres'] = e['pres'].replace(p + 'veis', p + 'véis')
        e['pret'] = f'{p}ví {p}viste {p}vio {p}vimos {p}visteis {p}vieron'.replace(p + 'vio', p + 'vió')
        e['imp'] = p + 'vé'
    if h == 'salir':
        e['imp'] = 'sobresal'
    return e


def spell(st, end, b):
    """stem plus ending, keeping the sound of the stem's last consonant"""
    e, t = end[0], b[-2:]
    front = e in 'eéií'
    if t == 'ar':
        if front:
            for a, z in (('gu', 'gü'), ('c', 'qu'), ('g', 'gu'), ('z', 'c')):
                if st.endswith(a):
                    return st[: -len(a)] + z + end
    elif not front:
        if b.endswith(('ger', 'gir')) and st.endswith('g'):
            return st[:-1] + 'j' + end
        if b.endswith('guir') and st.endswith('gu'):
            return st[:-1] + end
        if b.endswith('quir') and st.endswith('qu'):
            return st[:-2] + 'c' + end
        if b.endswith(('cer', 'cir')) and st.endswith('c'):
            soft = b[-4] in VOWELS and b not in ('mecer', 'cocer', 'escocer') or b.endswith(('necer', 'recer', 'decer')) and not b.endswith('ercer')
            return st[:-1] + ('zc' if soft else 'z') + end
    return st + end


def strong(b, st, how):
    """the stem when it carries the stress"""
    if b in HIATUS_IN:
        return HIATUS_IN[b]
    if b in HIATUS_IAR:
        return st[:-1] + 'í'
    if b in HIATUS_UAR:
        return st[:-1] + 'ú'
    if b.endswith('uir') and not b.endswith(('guir', 'quir')):
        return st + 'y'
    if not how:
        return st
    if b in ('adquirir', 'inquirir'):
        return st[:-2] + 'ier'
    if b == 'oler':
        return 'huel'
    old = {'ie': 'e', 'ue': 'u' if b == 'jugar' else 'o', 'i': 'e'}[how]
    i = st.rindex(old)
    x = st[:i] + how + st[i + 1 :]
    return x.replace('gue', 'güe') if b in ('avergonzar', 'degollar') else x


def weak(b, st, how):
    """the raised stem of -ir verbs: pidió, sintió, durmió"""
    if not how or not b.endswith('ir') or b in ('adquirir', 'inquirir', 'concernir', 'discernir'):
        return st
    old, new = ('o', 'u') if how == 'ue' else ('e', 'i')
    i = st.rindex(old)
    return st[:i] + new + st[i + 1 :]


def eir(b):
    """reír, sonreír, freír"""
    p = b[:-3]
    one = p in ('r', 'fr')  # one-syllable forms take no accent
    pres = [p + x for x in ('ío', 'íes', 'íe', 'eímos', 'eís', 'íen')]
    pret = [p + x for x in ('eí', 'eíste', 'io' if one else 'ió', 'eímos', 'eísteis', 'ieron')]
    subj = [p + x for x in ('ía', 'ías', 'ía', 'iamos', 'iais' if one else 'iáis', 'ían')]
    return pres, pret, subj, p + 'iendo'


def six(st, ends, b):
    return [spell(st, e, b) for e in ends]


def forms(v):
    b0, refl = base(v)
    d = entry(b0)
    b = b0.replace('ír', 'ir') if b0.endswith('ír') else b0
    t, st = b[-2:], b[:-2]
    how = d.get('change') or CH.get(b0) or CH.get(v)
    if how is None and b.endswith('ducir'):
        d = dict(d, pret=b[:-3] + 'j')
    A = AR if t == 'ar' else ER
    ir = ['o', 'es', 'e', 'imos', 'ís', 'en']
    S, W = strong(b, st, how), weak(b, st, how)
    pres = d['pres'].split() if ' ' in d.get('pres', '') else None
    if b0.endswith('eír'):
        pres, pret, subj, ger = eir(b0)
        d.update(pp='frito' if b0 == 'freír' else st + 'ído')
    else:
        pret = subj = None
        ger = d.get('ger')
    if not pres:
        E_ = ir if t == 'ir' else A[0]
        pres = [spell(S if i in (0, 1, 2, 5) else st, e, b) for i, e in enumerate(E_)]
        if 'pres' in d:
            pres[0] = d['pres']
        if b in ('criar', 'fiar', 'guiar', 'liar', 'piar'):
            pres[4] = st + 'ais'
        if b == 'huir':
            pres[4] = 'huis'
    # imperfect
    if 'impf' in d:
        impf = d['impf'].split()
    elif t == 'ar':
        impf = [st + x for x in 'aba abas aba ábamos abais aban'.split()]
    else:
        impf = [st + x for x in 'ía ías ía íamos íais ían'.split()]
    # preterite
    if not pret:
        p = d.get('pret', '')
        if ' ' in p:
            pret = p.split()
        elif p:
            pret = [p + x for x in ('e', 'iste', 'o', 'imos', 'isteis', 'eron' if p.endswith('j') else 'ieron')]
            if p.endswith('ic') and 'hacer' in b or b == 'satisfacer':
                pret[2] = p[:-1] + 'zo'
            if b == 'rehacer':
                pret[0], pret[2] = 'rehíce', 'rehízo'
        elif t == 'ar':
            pret = six(st, 'é aste ó amos asteis aron'.split(), b)
            if b in ('criar', 'fiar', 'guiar', 'liar', 'piar'):
                pret[0], pret[2] = st + 'e', st + 'o'
        elif st[-1] in 'aeo' or b.endswith('uir') and not b.endswith(('guir', 'quir')):
            i = 'i' if st[-1] == 'u' else 'í'
            pret = [st + x for x in ('í', i + 'ste', 'yó', i + 'mos', i + 'steis', 'yeron')]
            if b == 'huir':
                pret[0] = 'hui'
        else:
            drop = b.endswith(('ñer', 'ñir', 'llir', 'ller'))
            pret = [st + 'í', st + 'iste', W + ('ó' if drop else 'ió'), st + 'imos', st + 'isteis', W + ('eron' if drop else 'ieron')]
    # future, conditional
    f = d.get('fut') or b
    fut = [f + x for x in 'é ás á emos éis án'.split()]
    cond = [f + x for x in 'ía ías ía íamos íais ían'.split()]
    # present subjunctive
    if not subj:
        s = d.get('subj', '')
        if ' ' in s:
            subj = s.split()
        elif s:
            subj = [s + x for x in ('a', 'as', 'a', 'amos', 'áis', 'an')]
        elif t != 'ar' and d.get('pres') and ' ' not in d['pres'] or b0 == 'oír':
            s = pres[0][:-1]
            subj = [s + x for x in ('a', 'as', 'a', 'amos', 'áis', 'an')]
        else:
            nos = W if t == 'ir' else st
            if b.endswith('uir') and not b.endswith(('guir', 'quir')):
                nos = S
            subj = [spell(S if i in (0, 1, 2, 5) else nos, e, b) for i, e in enumerate(A[1])]
            if b in ('criar', 'fiar', 'guiar', 'liar', 'piar'):
                subj[4] = st + 'eis'
    # imperfect subjunctive from the ellos preterite
    r = pret[5][:-3]
    acc = {'a': 'á', 'e': 'é'}[r[-1]]
    subji = [r + 'ra', r + 'ras', r + 'ra', r[:-1] + acc + 'ramos', r + 'rais', r + 'ran']
    # imperative
    if d.get('imp') == '':
        imp = ['-'] * 5
    else:
        vos = b0[:-1] + 'd'
        imp = [d.get('imp') or pres[2], subj[2], subj[3], vos, subj[5]]
        if b0 == 'ir':
            imp[2] = 'vamos'
    # gerund, participle
    if not ger:
        if t == 'ar':
            ger = st + 'ando'
        elif st[-1] in 'aeo' or b.endswith('uir') and not b.endswith(('guir', 'quir')):
            ger = st + 'yendo'
        else:
            ger = W + ('endo' if b.endswith(('ñer', 'ñir', 'llir', 'ller')) else 'iendo')
    pp = d.get('pp')
    if not pp:
        k = next((x for x in PP if b0.endswith(x)), None)
        if k:
            pp = b0[: -len(k)] + PP[k]
        elif b0.endswith('olver'):
            pp = st[:-3] + 'uelto'
        elif t == 'ar':
            pp = st + 'ado'
        else:
            pp = st + ('ído' if st[-1] in 'aeo' else 'ido')
    if v in ONLY_3SG or v in ONLY_3:
        n = (2,) if v in ONLY_3SG else (2, 5)
        cut = lambda L: [x if i in n else '-' for i, x in enumerate(L)]  # noqa: E731
        pres, impf, pret, fut, cond, subj, subji = map(cut, (pres, impf, pret, fut, cond, subj, subji))
        imp = ['-'] * 5
    if b0 == 'soler':
        pret, fut, cond, subji, imp = ['-'] * 6, ['-'] * 6, ['-'] * 6, ['-'] * 6, ['-'] * 5
    return dict(lemma=v, refl=refl, pp=pp, ger=ger, present=pres, imperfect=impf, preterite=pret, future=fut, conditional=cond,
                subjunctive=subj, subjunctive_imperfect=subji, imperative=imp)


def se_form(x):
    """hablara -> hablase, habláramos -> hablásemos"""
    return re.sub(r'ra(s|mos|is|n)?$', lambda m: 'se' + (m[1] or ''), x)


ACC = dict(zip('aeiou', 'áéíóú'))
PLAIN = {v: k for k, v in ACC.items()}


def nuclei(w):
    """index of the vowel that would carry the stress, for each syllable"""
    out, i = [], 0
    while i < len(w):
        if w[i] == 'u' and w[i - 1 : i] in ('q', 'g') and w[i + 1 : i + 2] in tuple('eiéí'):
            i += 1
            continue
        if w[i] in VOWELS or w[i] == 'y' and i == len(w) - 1:
            j = i
            while j < len(w) and w[j] in VOWELS:
                j += 1
            run, k = w[i:j], 0
            while k < len(run):
                n = 1
                while k + n < len(run) and (run[k + n] in 'iuü' or run[k + n - 1] in 'iuü') and not (run[k + n - 1] in 'aeoáéíóú' and run[k + n] in 'aeoáéíóú'):
                    n += 1
                part = run[k : k + n]
                s = next((q for q, c in enumerate(part) if c in 'áéíóú'), None)
                s = s if s is not None else next((q for q, c in enumerate(part) if c in 'aeo'), len(part) - 1)
                out.append(i + k + s)
                k += n
            i = j
        else:
            i += 1
    return out


def attach(form, *pron):
    """an order, gerund or infinitive with its pronouns: di + me + lo = dímelo, levanta + te = levántate"""
    n = nuclei(form)
    marked = [i for i in n if form[i] in PLAIN]
    at = marked[0] if marked else n[-2] if len(n) > 1 and form[-1] in 'aeiouns' else n[-1]
    if pron[0] == 'nos' and form.endswith('mos') or pron[0] == 'se' and form.endswith('mos'):
        form = form[:-1]
    if pron[0] == 'os' and form.endswith('d') and form != 'id':
        form = form[:-1]
        if form.endswith('i'):
            return form[:-1] + 'íos'
    w = form + ''.join(pron)
    n = nuclei(w)
    place = len(n) - 1 - n.index(at) if at in n else 0
    plain = w[:at] + PLAIN.get(w[at], w[at]) + w[at + 1 :]
    hiatus = form[at] in 'íú' and (w[at - 1 : at] in tuple('aeo') or w[at + 1 : at + 2] in tuple('aeo'))
    need = place >= 2 or place == 1 and w[-1] not in 'aeiouns' or place == 0 and w[-1] in 'aeiouns' or hiatus
    return plain[:at] + ACC.get(plain[at], plain[at]) + plain[at + 1 :] if need else plain


DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'language_packs', 'es', 'conjugation')
FIELDS = {'past_participle': 'pp', 'gerund': 'ger', **{k: k for k in ('present', 'imperfect', 'preterite', 'future', 'conditional', 'subjunctive', 'subjunctive_imperfect', 'imperative')}}


def rows(name):
    with open(os.path.join(DATA, name), encoding='utf-8') as fh:
        return [json.loads(line) for line in fh if line.strip()]


def problems():
    errs, verbs = [], {r['lemma'] for r in rows('verbs.jsonl')}
    for r in rows('verbs.jsonl'):
        f = forms(r['lemma'])
        errs += [f'{r["lemma"]}: {k}' for k, own in FIELDS.items() if r[k] != f[own]]
    seen = set()
    for r in rows('sentences.jsonl'):
        i = r['id']
        if i in seen:
            errs.append(f'{i}: duplicate id')
        seen.add(i)
        if r['verb'] not in verbs:
            errs.append(f'{i}: {r["verb"]} is not in verbs.jsonl')
        if r['opts'][r['a']] != r['answer'] or len(set(r['opts'])) != len(r['opts']) or len(r['opts']) < 3:
            errs.append(f'{i}: options')
        if set(r.get('accept', [])) & set(r['opts']):
            errs.append(f'{i}: an accepted answer is offered as a wrong option')
        if r['task'] == 'form' and r['q'].count('___') != 1:
            errs.append(f'{i}: one blank')
        if r['task'] == 'form' and r['q'].replace('___', r['answer']) != r['tl']:
            errs.append(f'{i}: tl')
        if re.search(r'\d', r['tl']):
            errs.append(f'{i}: digits')
    return errs


def main(argv):
    if argv == ['--check']:
        errs = problems()
        print('\n'.join(errs) or f'OK: {len(rows("verbs.jsonl"))} verbs, {len(rows("sentences.jsonl"))} sentences')
        return 1 if errs else 0
    for v in argv:
        print(json.dumps(forms(v), ensure_ascii=False, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
