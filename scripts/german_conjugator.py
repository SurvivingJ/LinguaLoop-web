"""German verb forms by rule: the source of data/language_packs/de/conjugation/verbs.jsonl.

    python scripts/german_conjugator.py an+rufen "sich freuen" verstehen   print the forms
    python scripts/german_conjugator.py --check    verbs.jsonl against the rules, sentences.jsonl for shape

Write a verb as the word list does: `an+rufen` has a separable prefix, `sich freuen`
is reflexive. The plain spelling (`anrufen`) is NOT enough, because `übersetzen`
and `umfahren` exist with and without a separable prefix.

The rules were written for the pack. Where standard German has two forms the
commoner one is stored (wandte, half: hülfe is stored as würde helfen); other
accepted answers sit in the `accept` field of the sentence that needs them. The
table was compared with german-verbs-dict before it was stored: see
wiki/evaluations/german-pack-plan-2026-12-27.md.

A new strong verb needs a line in STRONG, a verb that takes sein needs a line in
SEIN; without them it is conjugated as a regular verb with haben, so check any
verb you add in a dictionary.
"""

import json
import os
import re
import sys

PERSONS = ['ich', 'du', 'er', 'wir', 'ihr', 'sie']
REFLEXIVE = ['mich', 'dich', 'sich', 'uns', 'euch', 'sich']
REFLEXIVE_DATIVE = ['mir', 'dir', 'sich', 'uns', 'euch', 'sich']

# base verb: stem of du/er (- if it does not change), Präteritum of er, participle without ge, Konjunktiv II of er (- if würde is used)
STRONG = {k: tuple(v.split()) for k, v in {
    'backen': '- backte backen -', 'befehlen': 'befiehl befahl befohlen -', 'beginnen': '- begann begonnen -',
    'beißen': '- biss bissen -', 'bergen': 'birg barg borgen -', 'betrügen': '- betrog betrogen -', 'trügen': '- trog trogen -',
    'biegen': '- bog bogen -', 'bieten': '- bot boten böte', 'binden': '- band bunden -', 'bitten': '- bat beten bäte',
    'blasen': 'bläs blies blasen -', 'bleiben': '- blieb blieben bliebe', 'braten': 'brät briet braten -',
    'brechen': 'brich brach brochen bräche', 'dringen': '- drang drungen -', 'essen': 'iss aß gessen äße',
    'fahren': 'fähr fuhr fahren führe', 'fallen': 'fäll fiel fallen fiele', 'fangen': 'fäng fing fangen finge',
    'finden': '- fand funden fände', 'fliegen': '- flog flogen flöge', 'fliehen': '- floh flohen -', 'fließen': '- floss flossen -',
    'fressen': 'friss fraß fressen -', 'frieren': '- fror froren -', 'geben': 'gib gab geben gäbe', 'gehen': '- ging gangen ginge',
    'gelingen': '- gelang gelungen gelänge', 'gelten': 'gilt galt golten -', 'genießen': '- genoss genossen -',
    'geschehen': 'geschieh geschah geschehen geschähe', 'gewinnen': '- gewann gewonnen -', 'gießen': '- goss gossen -',
    'gleichen': '- glich glichen -', 'gleiten': '- glitt glitten -', 'graben': 'gräb grub graben -', 'greifen': '- griff griffen -',
    'halten': 'hält hielt halten hielte', 'hängen': '- hing hangen hinge', 'heben': '- hob hoben -', 'heißen': '- hieß heißen hieße',
    'helfen': 'hilf half holfen -', 'klingen': '- klang klungen klänge', 'kneifen': '- kniff kniffen -', 'kommen': '- kam kommen käme',
    'kriechen': '- kroch krochen -', 'laden': 'läd lud laden -', 'lassen': 'läss ließ lassen ließe', 'laufen': 'läuf lief laufen liefe',
    'leiden': '- litt litten -', 'leihen': '- lieh liehen -', 'lesen': 'lies las lesen läse', 'liegen': '- lag legen läge',
    'lügen': '- log logen -', 'meiden': '- mied mieden -', 'messen': 'miss maß messen -', 'misslingen': '- misslang misslungen -',
    'nehmen': 'nimm nahm nommen nähme', 'pfeifen': '- pfiff pfiffen -', 'raten': 'rät riet raten riete', 'reiben': '- rieb rieben -',
    'reißen': '- riss rissen -', 'reiten': '- ritt ritten -', 'riechen': '- roch rochen -', 'ringen': '- rang rungen -',
    'rufen': '- rief rufen riefe', 'saufen': 'säuf soff soffen -', 'schaffen': '- schuf schaffen -', 'scheiden': '- schied schieden -',
    'scheinen': '- schien schienen schiene', 'schieben': '- schob schoben -', 'schießen': '- schoss schossen -',
    'schlafen': 'schläf schlief schlafen schliefe', 'schlagen': 'schläg schlug schlagen schlüge', 'schleichen': '- schlich schlichen -',
    'schließen': '- schloss schlossen -', 'schmeißen': '- schmiss schmissen -', 'schmelzen': 'schmilz schmolz schmolzen -',
    'schneiden': '- schnitt schnitten -', 'schreiben': '- schrieb schrieben schriebe', 'schreien': '- schrie schrien -',
    'schweigen': '- schwieg schwiegen schwiege', 'schwellen': 'schwill schwoll schwollen -', 'schwimmen': '- schwamm schwommen -',
    'schwinden': '- schwand schwunden -', 'schwingen': '- schwang schwungen -', 'schwören': '- schwor schworen -',
    'sehen': 'sieh sah sehen sähe', 'singen': '- sang sungen sänge', 'sinken': '- sank sunken sänke', 'sinnen': '- sann sonnen -',
    'sitzen': '- saß sessen säße', 'sprechen': 'sprich sprach sprochen spräche', 'springen': '- sprang sprungen spränge',
    'stechen': 'stich stach stochen -', 'stehen': '- stand standen stünde', 'stehlen': 'stiehl stahl stohlen -',
    'steigen': '- stieg stiegen stiege', 'sterben': 'stirb starb storben -', 'stinken': '- stank stunken -', 'stoßen': 'stöß stieß stoßen stieße',
    'streichen': '- strich strichen -', 'streiten': '- stritt stritten -', 'tragen': 'träg trug tragen trüge', 'treffen': 'triff traf troffen träfe',
    'treiben': '- trieb trieben triebe', 'treten': 'tritt trat treten träte', 'trinken': '- trank trunken tränke', 'tun': '- tat tan täte',
    'verderben': 'verdirb verdarb verdorben -', 'vergessen': 'vergiss vergaß vergessen vergäße', 'verlieren': '- verlor verloren verlöre',
    'verschwinden': '- verschwand verschwunden -', 'verzeihen': '- verzieh verziehen -', 'wachsen': 'wächs wuchs wachsen -',
    'waschen': 'wäsch wusch waschen -', 'weichen': '- wich wichen -', 'weisen': '- wies wiesen wiese', 'werben': 'wirb warb worben -',
    'werfen': 'wirf warf worfen -', 'wiegen': '- wog wogen -', 'winden': '- wand wunden -', 'ziehen': '- zog zogen zöge', 'zwingen': '- zwang zwungen -',
    'erschrecken': 'erschrick erschrak erschrocken -', 'empfehlen': 'empfiehl empfahl empfohlen -', 'preisen': '- pries priesen -',
    'schreiten': '- schritt schritten -', 'erlöschen': 'erlisch erlosch erloschen -', 'wägen': '- wog wogen -', 'schleifen': '- schliff schliffen -', 'spinnen': '- spann sponnen -',
}.items()}
# weak endings with a changed vowel: Präteritum, participle without ge, Konjunktiv II
MIXED = {k: tuple(v.split()) for k, v in {
    'bringen': 'brachte bracht brächte', 'denken': 'dachte dacht dächte', 'kennen': 'kannte kannt -', 'nennen': 'nannte nannt -',
    'brennen': 'brannte brannt -', 'rennen': 'rannte rannt -', 'senden': 'sendete sendet -', 'wenden': 'wendete wendet -',
}.items()}
# present singular (ich du er), Präteritum of er, participle, Konjunktiv II of er
PRESENT = {k: tuple(v.split()) for k, v in {
    'können': 'kann kannst kann konnte gekonnt könnte', 'müssen': 'muss musst muss musste gemusst müsste',
    'dürfen': 'darf darfst darf durfte gedurft dürfte', 'mögen': 'mag magst mag mochte gemocht möchte',
    'wollen': 'will willst will wollte gewollt wollte', 'sollen': 'soll sollst soll sollte gesollt sollte',
    'wissen': 'weiß weißt weiß wusste gewusst wüsste',
}.items()}
MODALS = ('können', 'müssen', 'dürfen', 'mögen', 'wollen', 'sollen')
# weak verbs whose last part looks like a strong one
WEAK = ('beantragen beauftragen veranlassen handhaben beabsichtigen bewältigen verleiten begleiten bereiten verbreiten einschalten erbeuten bedeuten vorbereiten '
        'berücksichtigen beinhalten umringen verklagen versinnlichen begrenzen erkälten entschleunigen befristen verspäten').split()
# the same spelling, weak in one meaning: the pack's meaning is weak
WEAK_BASE = ('auf+hängen', 'um+hängen', 'schaffen', 'verschaffen', 'an+schaffen', 'ab+schaffen', 'bewegen')
SEIN = set('''sein werden bleiben gehen kommen fahren fliegen laufen reisen wandern umgehen rennen springen steigen fallen sinken fließen gelingen misslingen
 geschehen passieren sterben wachsen schwimmen klettern reiten schleichen kriechen gleiten stürzen landen starten stolpern rutschen joggen verreisen
 einschlafen aufwachen aufstehen verschwinden entstehen erscheinen erschrecken explodieren platzen begegnen folgen fliehen flüchten scheitern
 umziehen einziehen abreisen anreisen ausreisen einreisen erkranken verunglücken vergehen auftauchen eintreten austreten auftreten ausrutschen
 zurückkehren verhungern ertrinken erfrieren verblühen auswandern einwandern segeln ansteigen aussteigen einsteigen umsteigen absteigen aufsteigen
 aufwachsen eintreffen gelangen geraten durchfallen ausfallen auffallen einfallen hinfallen umfallen zurücktreten zusammenbrechen entgehen entkommen eilen
 abbiegen loswerden eindringen schrumpfen altern reifen zusammenstoßen bummeln pendeln weichen'''.split())
SEIN_BASE = {'gehen', 'kommen', 'fahren', 'fliegen', 'laufen', 'reisen', 'steigen', 'fallen', 'springen', 'rennen', 'wachsen', 'kehren', 'fließen',
             'wandern', 'stürzen', 'folgen', 'weichen', 'sinken', 'bleiben', 'sterben', 'schmelzen'}
HABEN = set('''gefallen befahren überfallen verfolgen befolgen überfahren umgehen begehen übergehen bekommen hintergehen erfahren vertreten betreten
 überspringen übersteigen besteigen umfahren missfallen durchlaufen'''.split())
BOTH = set('fahren fliegen reiten schwimmen joggen segeln rudern surfen starten ziehen treten brechen einbrechen abbrechen aufbrechen ausziehen '
           'trocknen heilen tauchen verderben zerbrechen angehen schmelzen verbrennen rollen kippen reißen stoßen frieren einfrieren tauen abkühlen'.split())
# of those, the ones a sentence without an object builds with sein
BOTH_SEIN = set('fahren fliegen reiten schwimmen joggen segeln rudern starten ausziehen aufbrechen einbrechen schmelzen verbrennen reißen zerbrechen'.split())
INSEP = ('be', 'emp', 'ent', 'er', 'ge', 'miss', 'ver', 'zer', 'über', 'unter', 'wider', 'hinter', 'um', 'durch', 'voll', 'wieder')
NO_IMPERATIVE = set(MODALS) - {'wollen'} | set('gelingen misslingen geschehen passieren gefallen gehören schmecken gelten regnen schneien kosten entstehen stattfinden dauern bedeuten bestehen wiegen'.split())


def split(verb):
    """'sich an+melden' -> (True, 'an', 'melden')"""
    refl = verb.startswith('sich ')
    v = verb[5:] if refl else verb
    sep, _, base = v.rpartition('+')
    return refl, sep, base


def base_of(core):
    """The strong, mixed or irregular verb inside an inseparable one: verstehen -> (ver, stehen)."""
    if core in WEAK:
        return '', core
    if core in STRONG or core in MIXED or core in PRESENT or core in ('sein', 'haben', 'werden'):
        return '', core
    for p in sorted(INSEP, key=len, reverse=True):
        b = core[len(p):]
        if core == 'missverstehen':
            return 'missver', 'stehen'
        if core.startswith(p) and (b in STRONG or b in MIXED or b in PRESENT or b in ('haben', 'stehen')) and b not in ('schaffen',):
            return p, b
    return '', core


def has_ge(core, pre):
    if core.endswith('ieren') and core not in ('frieren', 'verlieren', 'schmieren', 'zieren'):
        return False
    if pre:
        return False
    return not re.match(r'(be|emp|ent|er|ge|miss|ver|zer)(?=[a-zäöüß]{3,})', core) or core in GE_WORDS


GE_WORDS = set('''beten bellen betteln beißen beben erben ernten erden gehen geben gelten gießen geizen gestikulieren gehren beugen beichten bergen
 geigen'''.split())
SEPARABLE_LIKE = set('übersetzen überlegen überzeugen übernachten überraschen überprüfen überqueren überweisen unterrichten unterschreiben unterstützen '
                     'unterstreichen untersuchen unterhalten wiederholen umarmen umfassen umgeben durchsuchen durchqueren hinterlassen widersprechen '
                     'überholen übertreiben überwachen überwinden überreden überfordern überschätzen unterschätzen unterdrücken untersagen unterteilen '
                     'überblicken überbrücken überarbeiten überfluten umkreisen umzingeln vollenden widerlegen durchschauen unterlegen überleben '
                     'überschreiten übertragen übertreffen überdenken überstehen unterliegen unterscheiden überqueren umringen überrollen '
                     'unterschlagen überbieten überfliegen'.split())


def whole_is(sep, core, word):
    return sep + core == word


def ending_e(stem):
    """arbeiten, reden, atmen, öffnen, rechnen: an e before -st and -t. Not wohnen, lernen, filmen, kommen."""
    return bool(re.search(r'([td]|[^aeiouäöüylrhmn][mn]|ch[mn])$', stem))


def forms(verb):
    refl, sep, core = split(verb)
    pre, b = base_of(core)
    if verb in WEAK_BASE or core in WEAK_BASE and core == b or (sep + '+' + core) in WEAK_BASE:
        pre, b, weak = '', core, True
    else:
        weak = False
    el = core.endswith(('eln', 'ern'))
    stem = core[:-1] if el or core == 'tun' else core[:-2]
    e = ending_e(stem)
    sib = bool(re.search(r'(s|ß|z|x)$', stem))
    kind = 'weak'
    if core == 'sein':
        pr, pt, pp, k2, k1 = 'bin bist ist sind seid sind', 'war warst war waren wart waren', 'gewesen', 'wäre wärst wäre wären wärt wären', 'sei seist sei seien seiet seien'
        kind, imp = 'irregular', ['sei', 'seid', 'seien Sie']
    elif b == 'haben' and not weak:
        P = lambda s: ' '.join(pre + x for x in s.split())
        pr, pt, pp, k2, k1 = P('habe hast hat haben habt haben'), P('hatte hattest hatte hatten hattet hatten'), ('' if pre else 'ge') + pre + 'habt', P('hätte hättest hätte hätten hättet hätten'), P('habe habest habe haben habet haben')
        kind, imp = 'irregular', [pre + 'hab', pre + 'habt', pre + 'haben Sie']
    elif core == 'werden':
        pr, pt, pp, k2, k1 = 'werde wirst wird werden werdet werden', 'wurde wurdest wurde wurden wurdet wurden', 'geworden', 'würde würdest würde würden würdet würden', 'werde werdest werde werden werdet werden'
        kind, imp = 'irregular', ['werde', 'werdet', 'werden Sie']
    elif b in PRESENT and not weak:
        a, d, c, past, part, kk = PRESENT[b]
        s = core[:-2]
        pr = ' '.join([pre + a, pre + d, pre + c, core, s + ('t' if not e else 'et'), core])
        pt = weak_past(pre + past)
        k2 = weak_past(pre + kk)
        k1 = ' '.join([s + 'e', s + 'est', s + 'e', core, s + 'et', core])
        pp = part if not pre else pre + part[2:]
        kind = 'modal' if core in MODALS else 'irregular'
        imp = ['wisse', 'wisst', 'wissen Sie'] if core == 'wissen' else ['-', '-', '-']
    else:
        ich = stem + 'e'
        if core.endswith('eln'):
            ich = stem[:-2] + 'le'
        du, er, ihr = stem + ('est' if e else 't' if sib else 'st'), stem + ('et' if e else 't'), stem + ('et' if e else 't')
        plural = core
        if core == 'tun':
            ich, du, er, plural, ihr = 'tue', 'tust', 'tut', 'tun', 'tut'
        change = None
        if not weak and b in STRONG:
            kind = 'strong'
            change, past, part, kk = STRONG[b]
            if change != '-':
                c = pre + change
                if re.search(r'(s|ß|z)$', c):
                    du = c + 't'
                else:
                    du = c + 'st'
                er = c if c.endswith('t') and b not in ('raten', 'halten', 'braten', 'laden') else c + ('t' if not re.search(r'(ät|ält|tt|lt)$', c) else '')
                if b == 'laden':
                    du, er = pre + 'lädst', pre + 'lädt'
            past = pre + past
            pt = strong_past(past) if not past.endswith('te') else weak_past(past)
            pp = (pre + part) if not has_ge(core, pre) else 'ge' + part
            k2 = strong_k2(pre + kk) if kk != '-' else None
        elif not weak and b in MIXED:
            kind = 'mixed'
            past, part, kk = ('wandte', 'wandt', '-') if whole_is(sep, core, 'einwenden') else MIXED[b]
            pt = weak_past(pre + past)
            pp = pre + part if pre else 'ge' + part
            k2 = weak_past(pre + kk) if kk != '-' else None
        else:
            if core == 'knien':
                du, er, ihr, e = 'kniest', 'kniet', 'kniet', True
            past = stem + ('ete' if e else 'te')
            pt = weak_past(past)
            insep = core in SEPARABLE_LIKE or (not sep and re.match(r'(über|unter|wider|hinter)', core)) or core in ('wiederholen', 'umarmen', 'vollenden')
            ge = has_ge(core, pre) and not insep
            if core in ('missachten', 'missbrauchen', 'recyceln'):
                ge = False
            pp = ('ge' if ge else '') + stem + ('et' if e else 't')
            if core == 'spalten':
                pp = 'gespalten'
            k2 = None
        pr = ' '.join([ich, du, er, plural, ihr, plural])
        ks = stem[:-2] + 'l' if core.endswith('eln') else stem
        k1 = ' '.join([ks + 'e', (stem + 'st' if el else stem + 'est'), ks + 'e', plural, (stem + 't' if el else stem + 'et'), plural])
        if change and change != '-' and re.search(r'e', core) and not re.search(r'[äöü]', change):
            one = pre + change
        elif core.endswith('eln'):
            one = stem[:-2] + 'le'
        elif core.endswith('ern') or e or re.search(r'(?<![eaiou])ig$', stem):
            one = stem + 'e'
        elif core == 'tun':
            one = 'tu'
        else:
            one = stem
        imp = [one, ihr, plural + ' Sie']
    S = lambda s: s.split() if isinstance(s, str) else s
    pr, pt, k1 = S(pr), S(pt), S(k1)
    own = k2 is not None
    k2 = S(k2) if own else ['würde ' + core, 'würdest ' + core, 'würde ' + core, 'würden ' + core, 'würdet ' + core, 'würden ' + core]
    whole = sep + core
    if whole in NO_IMPERATIVE or core in NO_IMPERATIVE and not sep:
        imp = ['-', '-', '-']
    if core == 'missverstehen':
        out_zu = 'misszuverstehen'
    else:
        out_zu = (sep + 'zu' + core) if sep else 'zu ' + core
    helper = auxiliary(whole, core, sep, refl)
    out = dict(infinitive=whole, closing={'wiederher': 'wieder her'}.get(sep, sep), separable=sep, reflexive=refl, kind=kind, praesens=pr, praeteritum=pt, konjunktiv2=k2, konjunktiv2_own=own, konjunktiv1=k1,
               imperativ=imp, partizip2=sep + pp, partizip1=(whole + 'd') if core != 'tun' else sep + 'tuend',
               zu_infinitiv=out_zu, hilfsverb=helper,
               helper='sein' if helper == 'sein' or helper == 'both' and whole in BOTH_SEIN else 'haben')
    if not own and sep:
        out['konjunktiv2'] = [x.replace(core, whole) for x in k2]
    return out


def weak_past(er):
    s = er[:-1]
    return [er, er + 'st', er, s + 'en', er + 't', s + 'en']


def strong_past(er):
    t = re.search(r'[td]$', er)
    sib = re.search(r'(s|ß)$', er)
    du = er + ('est' if t or sib else 'st')
    if er.endswith('ie'):
        return [er, er + 'st', er, er + 'n', er + 't', er + 'n']
    return [er, du, er, er + 'en', er + ('et' if t else 't'), er + 'en']


def strong_k2(er):
    s = er[:-1]
    return [er, s + 'est', er, s + 'en', s + 'et', s + 'en']


def auxiliary(whole, core, sep, refl):
    if refl or core in HABEN and not sep:
        return 'haben'
    if whole in BOTH:
        return 'both'
    if whole in SEIN or sep and core in SEIN_BASE and whole not in HABEN:
        return 'sein'
    return 'haben'


def clause(verb, tense, person, dative=False, subject=None):
    """The parts of a main clause: (finite, reflexive pronoun or '', closing part or '')."""
    f = forms(verb)
    refl = (REFLEXIVE_DATIVE if dative else REFLEXIVE)[person] if f['reflexive'] else ''
    sep, core = f['closing'], f['infinitive']
    aux = f['helper']
    if tense in ('praesens', 'praeteritum', 'konjunktiv1') or tense == 'konjunktiv2' and f['konjunktiv2_own']:
        return f[tense][person], refl, sep
    if tense == 'konjunktiv2':
        return forms('werden')['konjunktiv2'][person], refl, core
    if tense == 'futur':
        return forms('werden')['praesens'][person], refl, core
    if tense in ('perfekt', 'plusquamperfekt', 'konjunktiv2_past'):
        t = {'perfekt': 'praesens', 'plusquamperfekt': 'praeteritum', 'konjunktiv2_past': 'konjunktiv2'}[tense]
        return forms(aux)[t][person], refl, f['partizip2']
    if tense in ('passiv', 'passiv_praeteritum'):
        return forms('werden')['praesens' if tense == 'passiv' else 'praeteritum'][person], '', f['partizip2']
    raise KeyError(tense)


PACK = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'language_packs', 'de', 'conjugation')
STORED = {'present': 'praesens', 'simple_past': 'praeteritum', 'subjunctive_ii': 'konjunktiv2', 'subjunctive_i': 'konjunktiv1', 'imperative': 'imperativ',
          'past_participle': 'partizip2', 'zu_infinitive': 'zu_infinitiv', 'auxiliary': 'hilfsverb'}


def rows(name):
    with open(os.path.join(PACK, name), encoding='utf-8') as fh:
        return [json.loads(line) for line in fh if line.strip()]


def problems():
    """What is wrong with the stored files; an empty list means nothing."""
    out = []
    for r in rows('verbs.jsonl'):
        f = forms(r['key'])
        out += [f"{r['key']}: {k} is {r[k]!r}, the rules give {f[v]!r}" for k, v in STORED.items() if r[k] != f[v]]
    seen = set()
    for s in rows('sentences.jsonl'):
        if s['id'] in seen:
            out.append(f"{s['id']}: used twice")
        seen.add(s['id'])
        blanks, parts = s['q'].count('___'), s['answer'].split(' | ')
        if s['task'] == 'form':
            if blanks != len(parts):
                out.append(f"{s['id']}: {blanks} blanks, {len(parts)} parts in the answer")
            t = s['q']
            for p in parts:
                t = t.replace('___', p, 1)
            if t != s['tl']:
                out.append(f"{s['id']}: the finished sentence is not the question plus the answer")
        if s['opts'][s['a']] != s['answer'] or len(set(s['opts'])) != len(s['opts']) or not 3 <= len(s['opts']) <= 4:
            out.append(f"{s['id']}: options")
        if set(s.get('accept', [])) & set(s['opts']):
            out.append(f"{s['id']}: a wrong option is also an accepted answer")
        if re.search(r'\d', s['tl']):
            out.append(f"{s['id']}: digits")
    return out


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    if sys.argv[1:] == ['--check']:
        bad = problems()
        print('\n'.join(bad) or 'OK')
        sys.exit(bool(bad))
    for verb in sys.argv[1:]:
        for k, v in forms(verb).items():
            print(f"{k:16} {', '.join(v) if isinstance(v, list) else v}")
        print()
