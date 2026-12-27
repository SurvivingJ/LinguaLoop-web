"""French verb forms by rule: the source of data/language_packs/fr/conjugation/verbs.jsonl.

    python scripts/french_conjugator.py finir "se lever"   print the forms
    python scripts/french_conjugator.py --check            verbs.jsonl against the rules, sentences.jsonl for shape

The rules were written for the pack. Traditional spelling is used throughout
(je préférerai, il connaît, je paie); the accepted variants sit in the
`accept` field of the sentence that needs them. Before the table was stored
its forms were compared with the Lexique 3.83 word list and with the verbecc
library: see wiki/evaluations/french-pack-plan-2026-12-27.md.

A new irregular verb needs an entry in B (or a prefix pair in the pre() list);
without one it is conjugated as a regular verb of its ending, which is wrong
for an unlisted irregular, so check any verb you add in a dictionary.
"""

import json
import os
import sys
import re


def I(pres, pp, fut=None, ps=None, subj=None, impt=None, ppr=None, imp=None):
    return dict(pres=pres.split(), pp=pp, fut=fut, ps=ps, subj=subj, impt=impt, ppr=ppr, imp=imp)


def ind(sg, pl, sg3=None, pp=None, **k):  # sg stem(+s,+s,+t), nous stem
    return I(f'{sg}s {sg}s {sg3 or sg + "t"} {pl}ons {pl}ez {pl}ent', pp, **k)


B = {}
B['être'] = I('suis es est sommes êtes sont', 'été', 'ser', 'fu', 'soi', 'sois soyons soyez', 'étant', 'ét')
B['avoir'] = I('ai as a avons avez ont', 'eu', 'aur', 'eu', 'ai', 'aie ayons ayez', 'ayant')
B['aller'] = I('vais vas va allons allez vont', 'allé', 'ir', 'alla', ('aill', 'all'), 'va allons allez')
B['faire'] = I('fais fais fait faisons faites font', 'fait', 'fer', 'fi', ('fass', 'fass'))
B['dire'] = I('dis dis dit disons dites disent', 'dit', 'dir', 'di')
B['pouvoir'] = I('peux peux peut pouvons pouvez peuvent', 'pu', 'pourr', 'pu', ('puiss', 'puiss'), '')
B['vouloir'] = I(
    'veux veux veut voulons voulez veulent', 'voulu', 'voudr', 'voulu', ('veuill', 'voul'), 'veuille veuillons veuillez'
)
B['devoir'] = I('dois dois doit devons devez doivent', 'dû', 'devr', 'du')
B['savoir'] = I(
    'sais sais sait savons savez savent', 'su', 'saur', 'su', ('sach', 'sach'), 'sache sachons sachez', 'sachant'
)
B['valoir'] = I('vaux vaux vaut valons valez valent', 'valu', 'vaudr', 'valu', ('vaill', 'val'))
B['voir'] = I('vois vois voit voyons voyez voient', 'vu', 'verr', 'vi')
B['croire'] = I('crois crois croit croyons croyez croient', 'cru', 'croir', 'cru')
B['fuir'] = I('fuis fuis fuit fuyons fuyez fuient', 'fui', 'fuir', 'fui')
B['distraire'] = I('distrais distrais distrait distrayons distrayez distraient', 'distrait', 'distrair', None)
B['extraire'] = I('extrais extrais extrait extrayons extrayez extraient', 'extrait', 'extrair', None)
B['asseoir'] = I('assieds assieds assied asseyons asseyez asseyent', 'assis', 'assiér', 'assi')
B['venir'] = I('viens viens vient venons venez viennent', 'venu', 'viendr', 'vin')
B['tenir'] = I('tiens tiens tient tenons tenez tiennent', 'tenu', 'tiendr', 'tin')
B['prendre'] = I('prends prends prend prenons prenez prennent', 'pris', 'prendr', 'pri')
B['mettre'] = I('mets mets met mettons mettez mettent', 'mis', 'mettr', 'mi')
B['battre'] = I('bats bats bat battons battez battent', 'battu', 'battr', 'batti')
B['boire'] = I('bois bois boit buvons buvez boivent', 'bu', 'boir', 'bu')
B['recevoir'] = I('reçois reçois reçoit recevons recevez reçoivent', 'reçu', 'recevr', 'reçu')
B['émouvoir'] = I('émeus émeus émeut émouvons émouvez émeuvent', 'ému', 'émouvr', 'ému')
B['promouvoir'] = I('promeus promeus promeut promouvons promouvez promeuvent', 'promu', 'promouvr', 'promu')
B['mourir'] = I('meurs meurs meurt mourons mourez meurent', 'mort', 'mourr', 'mouru')
B['courir'] = I('cours cours court courons courez courent', 'couru', 'courr', 'couru')
B['conquérir'] = I('conquiers conquiers conquiert conquérons conquérez conquièrent', 'conquis', 'conquerr', 'conqui')
B['acquérir'] = I('acquiers acquiers acquiert acquérons acquérez acquièrent', 'acquis', 'acquerr', 'acqui')
for v in 'ouvrir couvrir offrir souffrir'.split():
    s = v[:-2]
    B[v] = I(f'{s}e {s}es {s}e {s}ons {s}ez {s}ent', v[:-3] + 'ert', v, s + 'i', impt=f'{s}e {s}ons {s}ez')
B['cueillir'] = I(
    'cueille cueilles cueille cueillons cueillez cueillent',
    'cueilli',
    'cueiller',
    'cueilli',
    impt='cueille cueillons cueillez',
)
B['bouillir'] = ind('bou', 'bouill', pp='bouilli', fut='bouillir', ps='bouilli')
for v in 'dormir partir sortir sentir servir mentir repentir'.split():
    s = v[:-2]
    B[v] = ind(s[:-1], s, pp=s + 'i', fut=v, ps=s + 'i')
B['vivre'] = ind('vi', 'viv', pp='vécu', fut='vivr', ps='vécu')
B['suivre'] = ind('sui', 'suiv', pp='suivi', fut='suivr', ps='suivi')
B['écrire'] = ind('écri', 'écriv', pp='écrit', fut='écrir', ps='écrivi')
B['inscrire'] = ind('inscri', 'inscriv', pp='inscrit', fut='inscrir', ps='inscrivi')
B['prescrire'] = ind('prescri', 'prescriv', pp='prescrit', fut='prescrir', ps='prescrivi')
B['lire'] = ind('li', 'lis', pp='lu', fut='lir', ps='lu')
B['rire'] = I('ris ris rit rions riez rient', 'ri', 'rir', 'ri')
B['suffire'] = ind('suffi', 'suffis', pp='suffi', fut='suffir', ps='suffi')
B['frire'] = I('fris fris frit - - -', 'frit', 'frir', None, impt='fris - -')
B['plaire'] = ind('plai', 'plais', 'plaît', pp='plu', fut='plair', ps='plu')
B['taire'] = ind('tai', 'tais', pp='tu', fut='tair', ps='tu')
for v in 'conduire traduire construire cuire produire détruire réduire séduire introduire déduire reproduire'.split():
    s = v[:-2]
    B[v] = ind(s, s + 's', pp=s + 't', fut=s + 'r', ps=s + 'si')
B['nuire'] = ind('nui', 'nuis', pp='nui', fut='nuir', ps='nuisi')
for v in 'connaître paraître'.split():
    s = v[:-4]
    B[v] = ind(s + 'i', s + 'iss', s + 'ît', pp=s[:-1] + 'u', fut=v[:-1], ps=s[:-1] + 'u')
B['naître'] = ind('nai', 'naiss', 'naît', pp='né', fut='naîtr', ps='naqui')
B['croître'] = ind('croî', 'croiss', pp='crû', fut='croîtr', ps='crû')
B['accroître'] = ind('accroi', 'accroiss', 'accroît', pp='accru', fut='accroîtr', ps='accru')
B['décroître'] = ind('décroi', 'décroiss', 'décroît', pp='décru', fut='décroîtr', ps='décru')
for v in 'éteindre peindre plaindre craindre joindre atteindre contraindre restreindre'.split():
    s = v[:-3]
    g = s[:-1] + 'gn'
    B[v] = ind(s, g, pp=s + 't', fut=v[:-1], ps=g + 'i')
B['coudre'] = I('couds couds coud cousons cousez cousent', 'cousu', 'coudr', 'cousi')
B['résoudre'] = ind('résou', 'résolv', pp='résolu', fut='résoudr', ps='résolu')
B['vaincre'] = I('vaincs vaincs vainc vainquons vainquez vainquent', 'vaincu', 'vaincr', 'vainqui')
B['convaincre'] = I(
    'convaincs convaincs convainc convainquons convainquez convainquent', 'convaincu', 'convaincr', 'convainqui'
)
B['conclure'] = I('conclus conclus conclut concluons concluez concluent', 'conclu', 'conclur', 'conclu')
B['exclure'] = I('exclus exclus exclut excluons excluez excluent', 'exclu', 'exclur', 'exclu')
B['inclure'] = I('inclus inclus inclut incluons incluez incluent', 'inclus', 'inclur', 'inclu')
B['clore'] = I('clos clos clôt - - closent', 'clos', 'clor', None)
B['rompre'] = ind('romp', 'romp', pp='rompu', fut='rompr', ps='rompi')
B['haïr'] = I('hais hais hait haïssons haïssez haïssent', 'haï', 'haïr', 'haï')
B['falloir'] = I('- - faut - - -', 'fallu', 'faudr', 'fallu', ('faill', 'faill'), '')
B['pleuvoir'] = I('- - pleut - - -', 'plu', 'pleuvr', 'plu', ('pleuv', 'pleuv'), '')
B['envoyer'] = I(
    'envoie envoies envoie envoyons envoyez envoient', 'envoyé', 'enverr', 'envoya', impt='envoie envoyons envoyez'
)


def pre(v, p, base, **o):
    b = B[base]

    def a(x):
        return x if x in ('-', '') else p + x

    d = {k: (a(x) if isinstance(x, str) and k not in ('impt',) else x) for k, x in b.items()}
    d['pres'] = [a(x) for x in b['pres']]
    if b['subj'] and isinstance(b['subj'], tuple):
        d['subj'] = tuple(p + x for x in b['subj'])
    if b['impt']:
        d['impt'] = ' '.join(p + x for x in b['impt'].split())
    d.update(o)
    B[v] = d


for v, p, b in [
    x.split('>')
    for x in """revenir>re>venir devenir>de>venir prévenir>pré>venir convenir>con>venir parvenir>par>venir provenir>pro>venir intervenir>inter>venir survenir>sur>venir souvenir>sou>venir
appartenir>appar>tenir retenir>re>tenir soutenir>sou>tenir contenir>con>tenir abstenir>abs>tenir détenir>dé>tenir obtenir>ob>tenir maintenir>main>tenir entretenir>entre>tenir
apprendre>ap>prendre comprendre>com>prendre surprendre>sur>prendre reprendre>re>prendre entreprendre>entre>prendre
commettre>com>mettre promettre>pro>mettre permettre>per>mettre admettre>ad>mettre remettre>re>mettre émettre>é>mettre transmettre>trans>mettre soumettre>sou>mettre compromettre>compro>mettre
débattre>dé>battre combattre>com>battre découvrir>dé>couvrir recouvrir>re>couvrir décrire>d>écrire relire>re>lire élire>é>lire revoir>re>voir revivre>re>vivre survivre>sur>vivre
poursuivre>pour>suivre parcourir>par>courir secourir>se>courir accueillir>ac>cueillir recueillir>re>cueillir endormir>en>dormir repartir>re>partir ressortir>res>sortir consentir>con>sentir ressentir>res>sentir desservir>des>servir
reconnaître>re>connaître disparaître>dis>paraître apparaître>ap>paraître rejoindre>re>joindre enfuir>en>fuir refaire>re>faire satisfaire>satis>faire déplaire>dé>plaire interrompre>inter>rompre équivaloir>équi>valoir sourire>sou>rire renvoyer>r>envoyer""".split()
]:
    pre(v, p, b)
for v, p in [('décevoir', 'dé'), ('concevoir', 'con'), ('percevoir', 'per'), ('apercevoir', 'aper')]:
    s = p + ''
    B[v] = I(' '.join(p + x for x in 'çois çois çoit cevons cevez çoivent'.split()), p + 'çu', p + 'cevr', p + 'çu')
pre('prévoir', 'pré', 'voir', fut='prévoir')
pre('pourvoir', 'pour', 'voir', fut='pourvoir', ps='pourvu')
pre('interdire', 'inter', 'dire')
B['interdire']['pres'][4] = 'interdisez'
pre('contredire', 'contre', 'dire')
B['contredire']['pres'][4] = 'contredisez'
RE = set(
    'vendre répondre descendre attendre perdre rendre entendre tendre détendre défendre dépendre prétendre suspendre correspondre pendre fondre mordre répandre tordre étendre confondre sous-entendre redescendre'.split()
)
AUXE = set(
    'aller partir venir sortir naître mourir devenir revenir arriver entrer rester tomber repartir intervenir parvenir survenir provenir décéder advenir'.split()
)
BOTH = set('monter descendre rentrer retourner passer redescendre ressortir apparaître convenir'.split())


def base(lem):
    x = lem
    if x == "s'en aller":
        return 'aller', 'en'
    if x == "s'en sortir":
        return 'sortir', 'en'
    if x.startswith('se '):
        return x[3:], 'se'
    if x.startswith("s'"):
        return x[2:], 'se'
    return x, None


DBL = 'breveter appeler rappeler jeter projeter rejeter épeler renouveler feuilleter'.split()


def er(v):
    s = v[:-2]

    def st(x, e):  # spelling before a/o
        if e and e[0] in 'aoâ':
            if x.endswith('g'):
                return x + 'e'
            if x.endswith('c'):
                return x[:-1] + 'ç'
        return x

    strong = s
    futs = v
    if v in DBL:
        strong = s + s[-1]
        futs = strong + 'er'
    elif re.search(r'(a|o|u)y$', s):
        strong = s[:-1] + 'i'
        futs = strong + 'er'
    elif re.search(r'e[^aeiouyéèxw]$', s):
        strong = s[:-2] + 'è' + s[-1]
        futs = strong + 'er'
    elif re.search(r'evr$', s):
        strong = s
    elif re.search(r'é(ch|gu|gn|br|vr|bl|gl|cl|dr|pr|tr|gr|[^aeiouyéè])$', s):
        i = s.rfind('é')
        strong = s[:i] + 'è' + s[i + 1 :]
    return dict(
        pres=[strong + 'e', strong + 'es', strong + 'e', st(s, 'o') + 'ons', s + 'ez', strong + 'ent'],
        pp=s + 'é',
        fut=futs,
        ps=st(s, 'a') + 'a',
        subj=(strong, s),
        impt=f'{strong}e {st(s, "o")}ons {s}ez',
        ppr=None,
        imp=None,
        er=True,
    )


def forms(lem):
    b, refl = base(lem)
    if b in B:
        d = dict(B[b])
    elif b.endswith('er'):
        d = er(b)
    elif b in RE:
        s = b[:-2]
        d = I(f'{s}s {s}s {s} {s}ons {s}ez {s}ent', s + 'u', b[:-1], s + 'i')
    elif b.endswith('ir'):
        s = b[:-2]
        d = I(f'{s}is {s}is {s}it {s}issons {s}issez {s}issent', s + 'i', b, s + 'i')
    else:
        raise KeyError(b)
    pr = d['pres']
    nous = pr[3]
    stem = d['imp'] or (nous[:-3] if nous != '-' else None)
    if b == 'falloir':
        stem = 'fall'
    if b == 'pleuvoir':
        stem = 'pleuv'
    if b in ('frire', 'clore'):
        stem = None
    E = ['ais', 'ais', 'ait', 'ions', 'iez', 'aient']

    def imp(i):
        if not stem:
            return '-'
        s = stem
        if E[i][0] == 'i':
            if d.get('er') and s.endswith('ge') and not b.endswith('éer'):
                s = s[:-1]
            if s.endswith('ç'):
                s = s[:-1] + 'c'
        return s + E[i]

    impf = [imp(i) for i in range(6)]
    f = d['fut']
    fut = [f + x for x in 'ai as a ons ez ont'.split()]
    cond = [f + x for x in E]
    if b == 'être':
        subj = 'sois sois soit soyons soyez soient'.split()
    elif b == 'avoir':
        subj = 'aie aies ait ayons ayez aient'.split()
    elif b == 'frire':
        subj = ['-'] * 6
    elif b == 'clore':
        subj = ['close', 'closes', 'close', 'closions', 'closiez', 'closent']
    else:
        if d['subj']:
            a, c = d['subj']
        else:
            a = pr[5][:-3]
            c = None
        subj = [a + 'e', a + 'es', a + 'e', (c + 'ions') if c else impf[3], (c + 'iez') if c else impf[4], a + 'ent']
        if b == 'rire' or b == 'sourire':
            subj[3], subj[4] = impf[3], impf[4]
    if b == 'neiger':
        pr = d['pres'] = ['-', '-', 'neige', '-', '-', '-']
        d['impt'] = ''
    if b in ('falloir', 'pleuvoir', 'neiger'):
        only = lambda L: ['-', '-', L[2], '-', '-', '-']
        impf, fut, cond, subj = map(only, (impf, fut, cond, subj))
    if d['impt'] is not None:
        it = d['impt'].split() or ['-'] * 3
    elif pr[3] == '-':
        it = ['-'] * 3
    else:
        it = [pr[1], pr[3], pr[4]]
    ppr = d['ppr'] or ((stem + 'ant') if stem else '-')
    ps = d['ps']
    if ps is None:
        ps3 = ps6 = '-'
    elif ps.endswith('a'):
        ps3 = ps
        x = ps[:-1]
        x = x[:-1] if (b.endswith('ger') and x.endswith('e')) else x
        x = x[:-1] + 'c' if x.endswith('ç') else x
        ps6 = x + 'èrent'
    else:
        ps3 = ps + 't'
        ps6 = ps + 'rent'
    if b in ('falloir', 'pleuvoir', 'neiger'):
        ps6 = '-'
    aux = 'être' if refl or b in AUXE else 'both' if b in BOTH else 'avoir'
    if b in ('distraire',) and refl:
        ps3 = ps6 = '-'
    return dict(
        lemma=lem,
        refl=refl,
        aux=aux,
        pp=d['pp'],
        ppr=ppr,
        present=pr,
        imparfait=impf,
        futur=fut,
        conditionnel=cond,
        subjonctif=subj,
        imperatif=it,
        passe_simple=[ps3, ps6],
    )


DATA = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'language_packs', 'fr', 'conjugation'
)
FIELDS = {
    'past_participle': 'pp',
    'present_participle': 'ppr',
    'present': 'present',
    'imperfect': 'imparfait',
    'future': 'futur',
    'conditional': 'conditionnel',
    'subjunctive': 'subjonctif',
    'imperative': 'imperatif',
    'past_historic_3': 'passe_simple',
    'auxiliary': 'aux',
}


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
