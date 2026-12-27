"""Italian verb forms by rule: the source of data/language_packs/it/conjugation/verbs.jsonl.

    python scripts/italian_conjugator.py finire alzarsi   print the forms
    python scripts/italian_conjugator.py --check          verbs.jsonl against the rules, sentences.jsonl for shape

The rules were written for the pack. Where standard Italian has two forms the
commoner one is stored (devo, credette, siederò); the other accepted answers
sit in the `accept` field of the sentence that needs them. Before the table
was stored its forms were compared with the Morph-it! word list and with the
verbecc library: see wiki/evaluations/italian-pack-plan-2026-12-27.md.

A new irregular verb needs an entry in IRR or a line in ENDINGS; without one
it is conjugated as a regular verb of its ending, which is wrong for most
-ere verbs, so check any verb you add in a dictionary.
"""

import json
import os
import re
import sys

PERSONS = ['io', 'tu', 'lui', 'noi', 'voi', 'loro']
NONE = ['-'] * 6


def V(pres=None, pp=None, pr=None, fut=None, impf=None, subj=None, imp=None, subji=None, ger=None, **k):
    """pres: six forms. pp: participle. pr: passato remoto of lui. fut: stem before -ò.
    impf: stem before -vo. subj: io form, or six forms. imp: tu (and voi). subji: stem before -ssi."""
    return dict(pres=pres, pp=pp, pr=pr, fut=fut, impf=impf, subj=subj, imp=imp, subji=subji, ger=ger, **k)


IRR = {
    'essere': V('sono sei è siamo siete sono', 'stato', 'fu', 'sar', None, 'sia sia sia siamo siate siano', 'sii siate', 'fo', 'essendo'),
    'avere': V('ho hai ha abbiamo avete hanno', 'avuto', 'ebbe', 'avr', None, 'abbia', 'abbi abbiate'),
    'andare': V('vado vai va andiamo andate vanno', 'andato', None, 'andr', None, 'vada', 'vai andate'),
    'dare': V('do dai dà diamo date danno', 'dato', 'diede', 'dar', None, 'dia dia dia diamo diate diano', 'dai date', 'de'),
    'stare': V('sto stai sta stiamo state stanno', 'stato', 'stette', 'star', None, 'stia stia stia stiamo stiate stiano', 'stai state', 'ste'),
    'fare': V('faccio fai fa facciamo fate fanno', 'fatto', 'fece', 'far', 'face', None, 'fai fate'),
    'dire': V('dico dici dice diciamo dite dicono', 'detto', 'disse', 'dir', 'dice', None, "di' dite"),
    'bere': V('bevo bevi beve beviamo bevete bevono', 'bevuto', 'bevve', 'berr', 'beve'),
    'potere': V('posso puoi può possiamo potete possono', 'potuto', 'poté', 'potr', None, None, ''),
    'volere': V('voglio vuoi vuole vogliamo volete vogliono', 'voluto', 'volle', 'vorr', imp=''),
    'dovere': V('devo devi deve dobbiamo dovete devono', 'dovuto', 'dovette', 'dovr', None, 'debba', ''),
    'sapere': V('so sai sa sappiamo sapete sanno', 'saputo', 'seppe', 'sapr', None, 'sappia', 'sappi sappiate'),
    'piacere': V('piaccio piaci piace piacciamo piacete piacciono', 'piaciuto', 'piacque', imp=''),
    'tacere': V('taccio taci tace tacciamo tacete tacciono', 'taciuto', 'tacque'),
    'rimanere': V('rimango rimani rimane rimaniamo rimanete rimangono', 'rimasto', 'rimase', 'rimarr'),
    'valere': V('valgo vali vale valiamo valete valgono', 'valso', 'valse', 'varr'),
    'tenere': V('tengo tieni tiene teniamo tenete tengono', 'tenuto', 'tenne', 'terr'),
    'venire': V('vengo vieni viene veniamo venite vengono', 'venuto', 'venne', 'verr'),
    'svenire': V('svengo svieni sviene sveniamo svenite svengono', 'svenuto', 'svenne'),
    'salire': V('salgo sali sale saliamo salite salgono', 'salito'),
    'uscire': V('esco esci esce usciamo uscite escono', 'uscito'),
    'riuscire': V('riesco riesci riesce riusciamo riuscite riescono', 'riuscito'),
    'morire': V('muoio muori muore moriamo morite muoiono', 'morto'),
    'sedere': V('siedo siedi siede sediamo sedete siedono', 'seduto', None, 'sieder'),
    'possedere': V('possiedo possiedi possiede possediamo possedete possiedono', 'posseduto', None, 'possieder'),
    'parere': V('paio pari pare paiamo parete paiono', 'parso', 'parve', 'parr', imp=''),
    'vedere': V(None, 'visto', 'vide', 'vedr'),
    'intravedere': V(None, 'intravisto', 'intravide', 'intravedr'),
    'prevedere': V(None, 'previsto', 'previde', 'prevedr'),
    'provvedere': V(None, 'provveduto', 'provvide', 'provveder'),
    'cadere': V(None, 'caduto', 'cadde', 'cadr'),
    'vivere': V(None, 'vissuto', 'visse', 'vivr'),
    'godere': V(None, 'goduto', None, 'godr'),
    'cuocere': V('cuocio cuoci cuoce cuociamo cuocete cuociono', 'cotto', 'cosse'),
    'cucire': V('cucio cuci cuce cuciamo cucite cuciono', 'cucito'),
    'porre': V('pongo poni pone poniamo ponete pongono', 'posto', 'pose', 'porr', 'pone'),
    'trarre': V('traggo trai trae traiamo traete traggono', 'tratto', 'trasse', 'trarr', 'trae'),
    'cogliere': V('colgo cogli coglie cogliamo cogliete colgono', 'colto', 'colse'),
    'togliere': V('tolgo togli toglie togliamo togliete tolgono', 'tolto', 'tolse'),
    'scegliere': V('scelgo scegli sceglie scegliamo scegliete scelgono', 'scelto', 'scelse'),
    'sciogliere': V('sciolgo sciogli scioglie sciogliamo sciogliete sciolgono', 'sciolto', 'sciolse'),
    'spegnere': V('spengo spegni spegne spegniamo spegnete spengono', 'spento', 'spense'),
    'apparire': V('appaio appari appare appariamo apparite appaiono', 'apparso', 'apparve'),
    'comparire': V('compaio compari compare compariamo comparite compaiono', 'comparso', 'comparve'),
    'scomparire': V('scompaio scompari scompare scompariamo scomparite scompaiono', 'scomparso', 'scomparve'),
    'riempire': V('riempio riempi riempie riempiamo riempite riempiono', 'riempito', ger='riempiendo'),
    'compiere': V('compio compi compie compiamo compite compiono', 'compiuto', 'compì', 'compir', 'compi', ger='compiendo', pr3p='compirono'),
    'soddisfare': V('soddisfo soddisfi soddisfa soddisfacciamo soddisfate soddisfano', 'soddisfatto', 'soddisfece', 'soddisfer', 'soddisface',
                    'soddisfi soddisfi soddisfi soddisfacciamo soddisfacciate soddisfino', 'soddisfa soddisfate'),
    'seppellire': V(None, 'sepolto'),
    'esigere': V(None, 'esatto'),
    'redigere': V(None, 'redatto', 'redasse'),
    'espellere': V(None, 'espulso', 'espulse'),
    'evolvere': V(None, 'evoluto'),
    'riflettere': V(None, 'riflettuto'),
    'espandere': V(None, 'espanso', 'espanse'),
    'convergere': V(None, None, 'converse'),
    'esplodere': V(None, 'esploso', 'esplose'),
    'scindere': V(None, 'scisso', 'scisse'),
    'rescindere': V(None, 'rescisso', 'rescisse'),
    'rompere': V(None, 'rotto', 'ruppe'),
    'interrompere': V(None, 'interrotto', 'interruppe'),
    'nascere': V(None, 'nato', 'nacque'),
    'vendere': V(None, 'venduto'),
    'discutere': V(None, 'discusso', 'discusse'),
    'piovere': V(None, 'piovuto', 'piovve'),
    'ardere': V(None, 'arso', 'arse'),
    'mordere': V(None, 'morso', 'morse'),
    'leggere': V(None, 'letto', 'lesse'),
    'friggere': V(None, 'fritto', 'frisse'),
    'proteggere': V(None, 'protetto', 'protesse'),
    'dirigere': V(None, 'diretto', 'diresse'),
    'prefiggere': V(None, 'prefisso', 'prefisse'),
    'distruggere': V(None, 'distrutto', 'distrusse'),
    'sconfiggere': V(None, 'sconfitto', 'sconfisse'),
    'porgere': V(None, 'porto', 'porse'),
    'muovere': V(None, 'mosso', 'mosse'),
    'rispondere': V(None, 'risposto', 'rispose'),
    'corrispondere': V(None, 'corrisposto', 'corrispose'),
    'nascondere': V(None, 'nascosto', 'nascose'),
    'chiedere': V(None, 'chiesto', 'chiese'),
    'concedere': V(None, 'concesso', 'concesse'),
    'succedere': V(None, 'successo', 'successe'),
    'perdere': V(None, 'perso', 'perse'),
    'disperdere': V(None, 'disperso', 'disperse'),
    'stringere': V(None, 'stretto', 'strinse'),
    'costringere': V(None, 'costretto', 'costrinse'),
    'restringere': V(None, 'ristretto', 'restrinse'),
    'vincere': V(None, 'vinto', 'vinse'),
    'convincere': V(None, 'convinto', 'convinse'),
    'offrire': V(None, 'offerto'),
    'soffrire': V(None, 'sofferto'),
}
# verbs with no participle in use
NO_PP = 'competere discernere splendere convergere prudere incombere pendere transigere'.split()
# compounds that follow the verb they contain
HEADS = 'dire fare porre trarre tenere venire valere vivere mettere cadere cogliere togliere leggere reggere scrivere muovere correre chiedere vedere cuocere salire apparire'.split()
FOLLOW = {
    'contraddire': 'dire', 'maledire': 'dire', 'benedire': 'dire', 'appartenere': 'tenere', 'richiedere': 'chiedere',
    'sopravvivere': 'vivere', 'convivere': 'vivere', 'riconoscere': 'conoscere', 'eleggere': 'leggere', 'correggere': 'reggere',
    'accadere': 'cadere', 'decadere': 'cadere', 'risalire': 'salire', 'prevalere': 'valere', 'equivalere': 'valere',
    'accogliere': 'cogliere', 'raccogliere': 'cogliere', 'distogliere': 'togliere', 'dispiacere': 'piacere', 'convenire': 'venire',
    'presiedere': None, 'possedere': None,
}
# ending -> (participle, passato remoto of lui): the longest ending wins
ENDINGS = {
    'endere': ('eso', 'ese'), 'udere': ('uso', 'use'), 'idere': ('iso', 'ise'), 'adere': ('aso', 'ase'), 'fondere': ('fuso', 'fuse'),
    'mettere': ('messo', 'mise'), 'scrivere': ('scritto', 'scrisse'), 'reggere': ('retto', 'resse'), 'correre': ('corso', 'corse'),
    'ergere': ('erso', 'erse'), 'orgere': ('orto', 'orse'), 'volgere': ('volto', 'volse'), 'iangere': ('ianto', 'ianse'),
    'iungere': ('iunto', 'iunse'), 'ungere': ('unto', 'unse'), 'ingere': ('into', 'inse'), 'solvere': ('solto', 'solse'),
    'sumere': ('sunto', 'sunse'), 'primere': ('presso', 'presse'), 'cuotere': ('cosso', 'cosse'), 'crescere': ('cresciuto', 'crebbe'),
    'conoscere': ('conosciuto', 'conobbe'), 'sistere': ('sistito', None), 'accorgere': ('accorto', 'accorse'), 'estinguere': ('estinto', 'estinse'),
    'distinguere': ('distinto', 'distinse'), 'muovere': ('mosso', 'mosse'),
}
REGULAR_ERE = 'credere cedere accedere procedere precedere eccedere decedere presiedere temere premere ricevere battere ripetere mietere'.split()
# -ire verbs without -isc-
PLAIN_IRE = (
    'aprire coprire scoprire offrire soffrire dormire partire ripartire sentire consentire dissentire servire seguire inseguire conseguire '
    'perseguire eseguire proseguire vestire rivestire investire fuggire sfuggire bollire divertire avvertire convertire invertire pentire mentire '
    'nutrire inghiottire applaudire assorbire'
).split()
AP = {'aprire': 'aperto', 'coprire': 'coperto', 'scoprire': 'scoperto'}
# the i of the stem is stressed: io invio, tu invii
STRESSED_I = 'inviare sciare spiare avviare rinviare deviare'.split()
ONLY_3SG = 'piovere nevicare bisognare'.split()
ONLY_3 = 'accadere avvenire succedere occorrere prudere volerci'.split()
AUX_ESSERE = (
    'essere stare andare venire arrivare partire ripartire entrare uscire riuscire tornare ritornare rientrare restare rimanere nascere morire '
    'cadere decadere diventare divenire piacere dispiacere parere sembrare bastare costare durare perdurare esistere accadere succedere '
    'avvenire occorrere bisognare apparire comparire scomparire sparire svanire svenire intervenire pervenire provenire derivare emergere '
    'riemergere sorgere giungere dipendere arrossire impazzire dimagrire impallidire appassire scappare sfuggire fuggire scoppiare crollare '
    'consistere sussistere risultare capitare spettare equivalere scaturire culminare decedere fiorire decrescere subentrare volerci'
).split()
# avere with a direct object, essere without one
AUX_OBJECT = (
    'finire cominciare ricominciare iniziare terminare continuare cambiare passare salire scendere aumentare diminuire migliorare '
    'peggiorare guarire bruciare affondare saltare girare crescere avanzare suonare maturare trascorrere rovinare risalire discendere '
    'mutare variare raddoppiare ingrassare invecchiare mancare importare precipitare evadere fallire cessare scattare esplodere '
    'evolvere degenerare penetrare scorrere servire valere sbarcare'
).split()
# both are standard with no object, sometimes with a difference of sense
AUX_EITHER = (
    'correre vivere piovere nevicare convenire appartenere prevalere sopravvivere convivere inciampare atterrare decollare approdare '
    'emigrare procedere accedere proseguire ricorrere scivolare assomigliare somigliare progredire dilagare lievitare ghiacciare '
    'rabbrividire transitare risaltare squillare'
).split()
AUX_BOTH = AUX_OBJECT + AUX_EITHER
CLITIC = {'andarsene': 'andare', 'fregarsene': 'fregare', 'cavarsela': 'cavare', 'farcela': 'fare', 'metterci': 'mettere', 'volerci': 'volere'}


def base(v):
    """the plain infinitive and True when the verb is reflexive"""
    if v in CLITIC:
        return CLITIC[v], v.endswith(('sene', 'sela'))
    if v.endswith('rsi'):
        b = v[:-2]
        if b.endswith(('por', 'dur')) or b in ('trar', 'attrar', 'contrar', 'distrar', 'estrar', 'protrar', 'ritrar', 'sottrar'):
            return b + 're', True
        return b + 'e', True
    return v, False


def entry(b):
    if b in IRR:
        return dict(IRR[b])
    h = FOLLOW.get(b, '')
    if h == '' and not b.endswith('are'):
        h = next((x for x in sorted(HEADS, key=len, reverse=True) if b != x and b.endswith(x) and b not in REGULAR_ERE and b not in PLAIN_IRE), None)
        if h == 'dire' and b not in FOLLOW:
            h = None
    if not h:
        return None
    if b.endswith('durre'):
        return None
    d = entry(h) or rest(h)
    p = b[: len(b) - len(h)]
    e = {}
    for k, x in d.items():
        if x is None or k in ('ere',):
            e[k] = x
        elif k == 'fut' and h == 'vedere':
            e[k] = p + 'veder'
        else:
            e[k] = ' '.join(p + y for y in x.split()) if x else x
    if h == 'dire':
        e['imp'] = f'{p}dici {p}dite'
    if h == 'fare':
        e['imp'] = f'{p}fai {p}fate'
    return e


def rest(b):
    """verbs built from their ending"""
    if b.endswith('durre'):
        s = b[:-5] + 'duc'
        return V(f'{s}o {s}i {s}e {s}iamo {s}ete {s}ono', b[:-5] + 'dotto', b[:-5] + 'dusse', b[:-1], s + 'e')
    if b.endswith('ere') and b not in REGULAR_ERE:
        x = next((k for k in sorted(ENDINGS, key=len, reverse=True) if b.endswith(k)), None)
        if x and b not in NO_PP:
            p = b[: -len(x)]
            return V(None, p + ENDINGS[x][0], p + ENDINGS[x][1] if ENDINGS[x][1] else None)
    if b in AP:
        return V(None, AP[b])
    return V()


def kind(b):
    if b.endswith('rre'):
        return 'rre'
    if b.endswith('ire'):
        if b in PLAIN_IRE or b in IRR and IRR[b]['pres'] or entry(b) and entry(b)['pres']:
            return 'ire'
        return 'ire_isc'
    return b[-3:]


def are(b):
    s = b[:-3]
    soft = s.endswith(('ci', 'gi', 'sci')) and b not in STRESSED_I  # mangiare: the i is only spelling
    i = s if b in STRESSED_I else s[:-1] if s.endswith('i') else s + 'h' if s.endswith(('c', 'g')) else s
    plural = s[:-1] if s.endswith('i') else i
    e = s[:-1] if soft else s + 'h' if s.endswith(('c', 'g')) else s
    return s, i, plural, e


def forms(v):
    b, refl = base(v)
    k = kind(b)
    d = entry(b) or rest(b)
    st = b[:-3]
    # present
    if d['pres']:
        pres = d['pres'].split()
    elif k == 'are':
        s, i, pl, _ = are(b)
        pres = [s + 'o', i + 'i', s + 'a', pl + 'iamo', s + 'ate', s + 'ano']
    elif k == 'ere':
        pres = [st + x for x in ('o', 'i', 'e', 'iamo', 'ete', 'ono')]
    elif k == 'ire':
        pres = [st + x for x in ('o', 'i', 'e', 'iamo', 'ite', 'ono')]
    else:
        pres = [st + x for x in ('isco', 'isci', 'isce', 'iamo', 'ite', 'iscono')]
    # imperfect, gerund, congiuntivo imperfetto
    ist = d['impf'] or b[:-2]
    if b == 'essere':
        impf = 'ero eri era eravamo eravate erano'.split()
    else:
        impf = [ist + x for x in ('vo', 'vi', 'va', 'vamo', 'vate', 'vano')]
    ger = d['ger'] or (ist + 'ndo' if not ist.endswith('i') else ist[:-1] + 'endo')
    ss = d['subji'] or ist
    subji = [ss + x for x in ('ssi', 'ssi', 'sse', 'ssimo', 'ste', 'ssero')]
    # future and conditional
    f = d['fut'] or (are(b)[3] + 'er' if k == 'are' else b[:-1])
    fut = [f + x for x in ('ò', 'ai', 'à', 'emo', 'ete', 'anno')]
    cond = [f + x for x in ('ei', 'esti', 'ebbe', 'emmo', 'este', 'ebbero')]
    # congiuntivo presente
    if d['subj'] and ' ' in d['subj']:
        subj = d['subj'].split()
    elif k == 'are' and not d['subj'] and not d['pres']:
        s, i, pl, _ = are(b)
        subj = [i + 'i'] * 3 + [pl + 'iamo', pl + 'iate', i + 'ino']
    else:
        x = d['subj'] or pres[0][:-1] + 'a'
        subj = [x, x, x, pres[3], pres[3][:-3] + 'ate', x + 'no']
    # imperative: tu, Lei, noi, voi, loro
    if d['imp'] == '':
        imp = ['-'] * 5
    else:
        a = d['imp'].split() if d['imp'] else [pres[2] if k == 'are' else pres[1], pres[4]]
        imp = [a[0], subj[0], pres[3], a[1], subj[5]]
    # participle
    pp = '-' if b in NO_PP else d['pp']
    if not pp:
        s = b[:-3]
        pp = s + 'ato' if k == 'are' else s + 'ito' if k.startswith('ire') else s + ('iuto' if s.endswith(('c', 'sc')) else 'uto')
    # passato remoto: io, lui, loro
    if d['pr']:
        x = d['pr']
        one = x[:-1] + 'i' if x.endswith('e') else x[:-1] + {'ì': 'ii', 'é': 'ei'}.get(x[-1], '')
        pr = [one, x, d.get('pr3p') or (x + 'ro' if x.endswith('e') else x[:-1] + 'erono')]
        if b == 'essere':
            pr = ['fui', 'fu', 'furono']
    elif k == 'are':
        s = b[:-3]
        pr = [s + 'ai', s + 'ò', s + 'arono']
    elif k.startswith('ire'):
        s = b[:-3]
        pr = [s + 'ii', s + 'ì', s + 'irono']
    else:
        s = b[:-3]
        pr = [s + 'ei', s + 'é', s + 'erono'] if s.endswith('t') and not s.endswith('st') else [s + 'etti', s + 'ette', s + 'ettero']
    if b in ('discernere', 'prudere'):
        pr = ['-'] * 3
    aux = 'essere' if refl or v == 'volerci' else 'both' if b in AUX_BOTH else 'essere' if b in AUX_ESSERE else 'avere'
    if v in ('farcela', 'metterci'):
        aux = 'avere'
    if pp == '-':
        aux = '-'
    if v in ONLY_3SG or v in ONLY_3:
        n = (2,) if v in ONLY_3SG else (2, 5)
        cut = lambda L: [x if i in n else '-' for i, x in enumerate(L)]  # noqa: E731
        pres, impf, fut, cond, subj, subji = map(cut, (pres, impf, fut, cond, subj, subji))
        imp, pr = ['-'] * 5, ['-', pr[1], pr[2] if 5 in n else '-']
    return dict(
        lemma=v,
        refl=refl,
        kind=k,
        aux=aux,
        pp=pp,
        ger=ger,
        presente=pres,
        imperfetto=impf,
        futuro=fut,
        condizionale=cond,
        congiuntivo=subj,
        congiuntivo_imperfetto=subji,
        imperativo=imp,
        passato_remoto=pr,
    )


DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'language_packs', 'it', 'conjugation')
FIELDS = {
    'past_participle': 'pp',
    'gerund': 'ger',
    'present': 'presente',
    'imperfect': 'imperfetto',
    'future': 'futuro',
    'conditional': 'condizionale',
    'subjunctive': 'congiuntivo',
    'subjunctive_imperfect': 'congiuntivo_imperfetto',
    'imperative': 'imperativo',
    'past_historic_io_lui_loro': 'passato_remoto',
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
