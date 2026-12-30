#!/usr/bin/env python3
"""Write the Ink and Lacquer colour tokens into static/css/styles.css (ADR-081).

One table of colours per theme and mode (taken from the clickable prototype,
v13) becomes one CSS block per theme and mode, between the
GENERATED-TOKENS:START / END markers. Every text pair is checked to reach
4.5:1; where the accent would not, it is darkened (light) or lightened (dark)
until it does.

    python scripts/build_theme_tokens.py          # rewrites the block
    python scripts/build_theme_tokens.py --check  # exit 1 if styles.css is out of date
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSS = os.path.join(ROOT, 'static', 'css', 'styles.css')
START = '/* GENERATED-TOKENS:START (Ink and Lacquer, ADR-081) */\n'
END = '/* GENERATED-TOKENS:END */'

def hx(c):
    c=c.lstrip('#')
    return tuple(int(c[i:i+2],16) for i in (0,2,4))
def lum(c):
    def ch(v):
        v/=255
        return v/12.92 if v<=0.03928 else ((v+0.055)/1.055)**2.4
    r,g,b=hx(c); return 0.2126*ch(r)+0.7152*ch(g)+0.0722*ch(b)
def cr(a,b):
    la,lb=sorted((lum(a),lum(b)),reverse=True); return (la+0.05)/(lb+0.05)
def mix(a,b,t):
    A,B=hx(a),hx(b); return '#%02x%02x%02x'%tuple(round(A[i]*t+B[i]*(1-t)) for i in range(3))
def rgb(c,a): r,g,b=hx(c); return f'rgb({r} {g} {b} / {a}%)'

# Prototype v13 palettes. lq = app ground, card = surface, lq3 = sunken.
T = {
 'default': {
  'dark': dict(lq='#14110F',card='#1A1613',lq3='#2A2420',line='#2E2824',line2='#4A4139',ink='#EDE6DA',ink2='#A89E91',red='#C93D22',redd='#B8321A',redl='#F06A4A',gold='#D4AF63',gold2='#E8C777',hair=(212,175,99),hero=('#2A2018','#1A1613'),nav='#0E0C0B',ongold='#1A1613'),
  'light': dict(lq='#F5EEE2',card='#FFFFFF',lq3='#F2EADC',line='#E0D3BC',line2='#CDBD9F',ink='#231D18',ink2='#6B6157',red='#C93D22',redd='#B8321A',redl='#B8321A',gold='#B8862B',gold2='#8E6410',cline='#E3D5BD',shd=(60,40,20),hero=('#FFF4E2','#FFFFFF'),nav='#FBF7EF',ongold='#1A1613'),
 },
 'stillwater': {
  'dark': dict(lq='#0E1918',card='#122120',lq3='#1C2F2D',line='#22403C',line2='#33574F',ink='#E4EFEC',ink2='#93ADA7',hair=(127,196,180),hero=('#173230','#122120'),nav='#091110',gold='#7FC4B4',gold2='#A6DCCD',red='#2F8F83',redd='#24786D',redl='#6FC7B8',ongold='#0A1A18'),
  'light': dict(lq='#EEF5F2',card='#FFFFFF',lq3='#E3EEEA',line='#C6DAD2',line2='#A9C6BB',ink='#13302C',ink2='#4E6B65',cline='#C3D9D0',shd=(20,60,55),hero=('#E2F2EC','#FFFFFF'),nav='#F4F9F7',gold='#2E7D70',gold2='#1F6359',red='#2F8F83',redd='#236F65',redl='#236F65',ongold='#FFFFFF'),
 },
 'midnight': {
  'dark': dict(lq='#0D101B',card='#121626',lq3='#1C2133',line='#262C42',line2='#3A425E',ink='#E7EAF3',ink2='#9AA2BB',hair=(176,190,220),hero=('#1D2440','#121626'),nav='#080A11',gold='#B9C5E0',gold2='#D7DFF0',red='#4A63C9',redd='#3B52AE',redl='#8FA4F0',ongold='#0D1020'),
  'light': dict(lq='#EFF1F8',card='#FFFFFF',lq3='#E4E8F3',line='#CBD1E3',line2='#AEB7D1',ink='#141A2E',ink2='#525B78',cline='#CAD0E4',shd=(25,30,70),hero=('#E3E8FA','#FFFFFF'),nav='#F5F6FB',gold='#3E4E86',gold2='#2C3A6C',red='#3A54B4',redd='#2E4496',redl='#2E4496',ongold='#FFFFFF'),
 },
 'sakura': {
  'dark': dict(lq='#180E14',card='#1F1219',lq3='#2C1B25',line='#3A2430',line2='#563646',ink='#F3E6EC',ink2='#BC9AAA',hair=(232,166,186),hero=('#341C29','#1F1219'),nav='#100A0D',gold='#E8A6BA',gold2='#F4C6D3',red='#C0407C',redd='#A33468',redl='#EE86B2',ongold='#2A0F1C'),
  'light': dict(lq='#FAF1F4',card='#FFFFFF',lq3='#F5E6EC',line='#EACFD9',line2='#D9AEBF',ink='#2A1620',ink2='#7A5566',cline='#EBCFDA',shd=(90,30,55),hero=('#FCE3EC','#FFFFFF'),nav='#FDF6F8',gold='#A4436F',gold2='#86325A',red='#C0407C',redd='#9C2F63',redl='#9C2F63',ongold='#FFFFFF'),
 },
 'forest': {
  'dark': dict(lq='#0E1510',card='#131C15',lq3='#1D2920',line='#25362A',line2='#37503D',ink='#E6EFE6',ink2='#9AB09E',hair=(188,178,104),hero=('#1D2E1F','#131C15'),nav='#090E0A',gold='#C2B46A',gold2='#D9CC86',red='#3E8E57',redd='#2F7D46',redl='#7CC892',ongold='#141A0C'),
  'light': dict(lq='#F1F5EC',card='#FFFFFF',lq3='#E6EDDF',line='#CEDAC3',line2='#AFC1A2',ink='#14241A',ink2='#566B5C',cline='#CCD9C1',shd=(30,60,30),hero=('#E8F1DC','#FFFFFF'),nav='#F6F9F2',gold='#6B7A27',gold2='#4F5C18',red='#2F7D46',redd='#256238',redl='#256238',ongold='#FFFFFF'),
 },
 'inkstone': {
  'dark': dict(lq='#131417',card='#18191D',lq3='#25262B',line='#2E3036',line2='#464951',ink='#ECEAE5',ink2='#A3A19A',hair=(200,198,190),hero=('#2A1D1A','#18191D'),nav='#0C0D0F',gold='#CFCBC1',gold2='#E8E4DA',red='#B5331E',redd='#962816',redl='#E8674E',ongold='#141517'),
  'light': dict(lq='#F5F2EA',card='#FFFFFF',lq3='#ECE7DB',line='#DAD3C3',line2='#BDB4A0',ink='#0E1116',ink2='#4A4843',cline='#D9D2C2',shd=(30,30,30),hero=('#F7E6E0','#FFFFFF'),nav='#FAF8F3',gold='#3B3A36',gold2='#2A2926',red='#B5331E',redd='#8C2516',redl='#8C2516',ongold='#FFFFFF'),
 },
}
# Highlight text that follows the theme (v13). None = each study language's own red.
LRED = {'stillwater':('#6FC7B8','#236F65'),'midnight':('#8FA4F0','#2E4496'),'sakura':('#EE86B2','#9C2F63'),'forest':('#7CC892','#256238')}
LANG_RED = {'dark':{'zh':'#E8634A','ja':'#EC6A45','es':'#E2774A','de':'#E8636A'},'light':{'zh':'#B0281A','ja':'#A6321A','es':'#A6441F','de':'#9E1F2A'}}
SEM = {
 'light': dict(good='#2E7A3D',goodh='#245F30',bad='#B0281A',badh='#8E2014',warn='#7A5508',warncore='#C28F2C',info='#2B5F9E',t=('#C2362C','#B35F08','#1C7648','#2B5F9E','#6A6258')),
 'dark':  dict(good='#7CC48E',goodh='#97D3A6',bad='#F2836C',badh='#F6A08E',warn='#E9BE55',warncore='#E9BE55',info='#8FB4EA',t=('#F2836C','#F0A04B','#7CC48E','#8FB4EA','#A89E91')),
}
# Test types (listening / reading / dictation) per theme (ADR-081): the spine,
# glyph tile and type tag on the Tests page. Light values sit on paper or white;
# dark values are lightened from them until they pass on the dark ground.
TYPE = {
 'default':    dict(listen='#B8321A', read='#2E5C8A', dict='#8A6212'),
 'inkstone':   dict(listen='#A12C19', read='#3D4B5C', dict='#7A5A1E'),
 'stillwater': dict(listen='#1F6B61', read='#3A5A86', dict='#7A5A2E'),
 'midnight':   dict(listen='#2E4496', read='#5B3E8E', dict='#22656F'),
 'sakura':     dict(listen='#9C2F63', read='#6A3E7E', dict='#4F6B45'),
 'forest':     dict(listen='#256238', read='#6E4B2E', dict='#2E5E73'),
}
LIGHT_TXT='#FFF3E6'
warn=[]
def block(name, mode, p):
    s=SEM[mode]; dark = mode=='dark'
    surf=p['card']; bg=p['lq']
    def need(label, fg, bgc, minr=4.5):
        r=cr(fg,bgc)
        if r<minr: warn.append(f'{name}/{mode} {label} {fg} on {bgc} = {r:.2f}')
    # --brand is both a fill (with --brand-ink on it) and a text colour, so it
    # has to reach 4.5:1 on the ground and on cards. Dark: the light accent
    # with dark ink on it (as the November palette did). Light: the accent,
    # darkened until cream text on it and it on white both pass.
    if dark:
        brand=p['redl']
        for c in (surf,bg):
            while cr(brand,c)<4.5: brand=mix(brand,'#ffffff',0.9)
        brand_hover=mix(brand,'#ffffff',0.82)
        brand_ink=max((LIGHT_TXT,p['lq'],'#000000'),key=lambda c: cr(c,brand))
        brand_ink = p['lq'] if cr(p['lq'],brand)>=4.5 else brand_ink
    else:
        brand=p['red']
        while cr(LIGHT_TXT,brand)<4.5 or cr(brand,surf)<4.5 or cr(brand,bg)<4.5: brand=mix(brand,'#000000',0.94)
        brand_hover=p['redd']
        while cr(LIGHT_TXT,brand_hover)<4.5: brand_hover=mix(brand_hover,'#000000',0.94)
        brand_ink=LIGHT_TXT
    need('brand on surface',brand,surf); need('brand on bg',brand,bg)
    need('brand-ink',brand_ink,brand)
    ink3=p['ink2']
    for c in (bg,surf,p['lq3']): need('ink-3',ink3,c)
    # also the selected tab's label, which sits on the sunken surface
    gold2=p['gold2']
    if not dark:
        while cr(gold2,p['lq3'])<4.5: gold2=mix(gold2,'#000000',0.97)
    for c in (surf,bg,p['lq3']): need('glow-text',gold2,c)
    need('glow-ink',p['ongold'],p['gold'])
    # a theme's paper variant (name '<theme>/paper') keeps the theme's accent
    hl = LRED.get(name.split('/')[0])
    if hl: need('accent-text',hl[0] if dark else hl[1],surf)
    else:
        for k,v in LANG_RED[mode].items(): need('accent-text-'+k,v,surf)
    for k in ('good','bad','warn','info'): need(k,s[k],surf)
    if dark:
        h=p['hair']; line_card=f'rgb({h[0]} {h[1]} {h[2]} / 55%)'
        card_shadow=f'inset 0 0 0 1px rgb({h[0]} {h[1]} {h[2]} / 7%), 0 0 20px -8px rgb({h[0]} {h[1]} {h[2]} / 35%)'
        shadow='0 10px 30px rgb(0 0 0 / 45%)'; sh_sm='0 1px 2px rgb(0 0 0 / 40%)'; sh_md='0 4px 14px rgb(0 0 0 / 45%)'
        scrim='rgb(0 0 0 / 60%)'
    else:
        d=p['shd']; line_card=p['cline']
        card_shadow=f'0 1px 2px rgb({d[0]} {d[1]} {d[2]} / 12%), 0 10px 22px -12px rgb({d[0]} {d[1]} {d[2]} / 42%)'
        shadow=f'0 10px 30px rgb({d[0]} {d[1]} {d[2]} / 14%)'; sh_sm=f'0 1px 2px rgb({d[0]} {d[1]} {d[2]} / 8%)'; sh_md=f'0 4px 14px rgb({d[0]} {d[1]} {d[2]} / 12%)'
        scrim=f'rgb({d[0]} {d[1]} {d[2]} / 50%)'
    L=[]
    a=L.append
    a(f'--bg: {bg.lower()};'); a(f'--surface: {surf.lower()};'); a(f'--surface-2: {p["lq3"].lower()};')
    a(f'--ink: {p["ink"].lower()};'); a(f'--ink-2: {p["ink2"].lower()};'); a(f'--ink-3: {ink3.lower()};')
    a(f'--line: {p["line"].lower()};'); a(f'--line-strong: {p["line2"].lower()};')
    a(f'--card-line: {line_card.lower() if line_card.startswith("#") else line_card};'); a(f'--card-shadow: {card_shadow};')
    a(f'--brand: {brand.lower()};'); a(f'--brand-hover: {brand_hover.lower()};'); a(f'--brand-ink: {brand_ink.lower()};')
    t=0.16
    while cr(brand,mix(brand,surf,t))<4.5 and t>0.06: t-=0.01
    wash=mix(brand,surf,t)
    a(f'--brand-wash: {wash};')
    need('brand on brand-wash',brand,wash)
    a(f'--glow: {p["gold"].lower()};'); a(f'--glow-text: {gold2.lower()};'); a(f'--glow-wash: {mix(p["gold"],surf,0.16)};'); a(f'--glow-ink: {p["ongold"].lower()};')
    if hl: a(f'--accent-text: {(hl[0] if dark else hl[1]).lower()};')
    # A tag is its colour on its own wash: thin the wash until the text reads.
    washes={}
    for k,share in (('good',0.16),('bad',0.16),('warn',0.18),('info',0.16)):
        base=s['warncore'] if k=='warn' else s[k]
        while cr(s[k],mix(base,surf,share))<4.5 and share>0.06: share-=0.01
        washes[k]=mix(base,surf,share)
        need(f'{k} on its wash',s[k],washes[k])
    a(f'--good: {s["good"].lower()};'); a(f'--good-hover: {s["goodh"].lower()};'); a(f'--good-wash: {washes["good"]};')
    a(f'--bad: {s["bad"].lower()};'); a(f'--bad-hover: {s["badh"].lower()};'); a(f'--bad-wash: {washes["bad"]};')
    a(f'--warn: {s["warn"].lower()};'); a(f'--warn-core: {s["warncore"].lower()};'); a(f'--warn-wash: {washes["warn"]};')
    a(f'--info: {s["info"].lower()};'); a(f'--info-wash: {washes["info"]};')
    for i,c in enumerate(s['t'],1): a(f'--t{i}: {c.lower()};')
    for k,c in TYPE[name.split('/')[0]].items():
        if dark:
            while min(cr(c,surf),cr(c,bg),cr(c,mix(c,surf,0.12)))<4.6: c=mix(c,'#ffffff',0.88)
        else:
            need(f'type-{k} under cream',LIGHT_TXT,c)
        tw=0.14
        while cr(c,mix(c,surf,tw))<4.5 and tw>0.06: tw-=0.01
        tint=mix(c,surf,tw)
        need(f'type-{k}',c,surf); need(f'type-{k} on its wash',c,tint)
        a(f'--type-{k}: {c.lower()};'); a(f'--type-{k}-wash: {tint};')
    a(f'--hero-a: {p["hero"][0].lower()};'); a(f'--hero-b: {p["hero"][1].lower()};'); a(f'--hero-ink: {p["ink"].lower()};'); a(f'--hero-dim: {p["ink2"].lower()};')
    a(f'--scrim: {scrim};'); a(f'--shadow: {shadow};'); a(f'--shadow-sm: {sh_sm};'); a(f'--shadow-md: {sh_md};')
    a(f'--focus-ring: {rgb(p["redl"] if dark else p["red"],30)};')
    a(f'--nav-bg: {rgb(p["nav"],92)};')
    a(f'--slate-800: {mix(p["ink"],surf,0.85)};'); a(f'--slate-700: {mix(p["ink"],surf,0.72)};'); a(f'--slate-400: {mix(p["ink2"],surf,0.6)};')
    a(f'color-scheme: {mode};')
    return L

PAPER = {'default': '#FAF6EE', 'inkstone': '#F7F4EC'}


def paper(name):
    """The theme's light palette on a paper ground (cream for Dojo and Inkstone)."""
    p = dict(T[name]['light'])
    ground = PAPER.get(name) or mix(p['lq'], '#FFFFFF', 0.5)
    p.update(card=ground, lq=mix(ground, '#000000', 0.97), lq3=mix(ground, '#000000', 0.95),
             line='#E2D6C2' if name in PAPER else p['line'], cline='#E2D6C2' if name in PAPER else p['cline'])
    return p


def emit(sel, lines, indent='  '):
    return sel+' {\n'+''.join(indent+l+'\n' for l in lines)+'}\n'

out=[]
out.append(START)
# Dark blocks key off html[data-scheme='dark'] — the RESOLVED scheme, set
# before first paint by js/pages/base-head.js and kept in sync by
# theme-manager.js (forced mode, or the system setting in system mode).
# That is one selector per block; keying off the system media query plus
# data-mode instead would emit every dark block twice, verbatim.
for name in T:
    for mode in ('light','dark'):
        p=T[name][mode]; L=block(name,mode,p)
        if name=='default':
            sel = ':root' if mode=='light' else ":root[data-scheme='dark']:not([data-theme])"
        else:
            sel = f":root[data-theme='{name}']" if mode=='light' else f":root[data-theme='{name}'][data-scheme='dark']"
        out.append(emit(sel, L))
        out.append('\n')
    # .ld-paper in dark mode: a light island (test selection keeps paper cards,
    # ADR-081). The theme's light tokens on a paper ground, with a deeper shadow
    # that reads on lacquer. In light mode the page is already light.
    P=paper(name)
    L=[l for l in block(name+'/paper','light',P) if not l.startswith('--card-shadow')]
    L.insert(L.index(next(l for l in L if l.startswith('--brand:'))),
             '--card-shadow: inset 0 1px 0 rgb(255 255 255 / 80%), 0 16px 30px -12px rgb(0 0 0 / 80%);')
    if name=='default':
        sel = ":root[data-scheme='dark']:not([data-theme]) .ld-paper"
    else:
        sel = f":root[data-theme='{name}'][data-scheme='dark'] .ld-paper"
    out.append(emit(sel, L))
    out.append('\n')

def main(argv=None):
    parser = argparse.ArgumentParser(description='Write the theme token blocks in static/css/styles.css.')
    parser.add_argument('--check', action='store_true',
                        help='write nothing; exit 1 if the file is out of date')
    args = parser.parse_args(argv)
    if warn:
        print('\n'.join(warn))
        return 1
    gen = ''.join(out).rstrip('\n') + '\n\n'
    with open(CSS, encoding='utf-8') as fh:
        css = fh.read()
    a, b = css.index(START), css.index(END)
    new = css[:a] + gen + css[b:]
    if args.check:
        if new != css:
            print('static/css/styles.css tokens are out of date: run scripts/build_theme_tokens.py')
            return 1
        print('static/css/styles.css tokens are up to date')
        return 0
    with open(CSS, 'w', encoding='utf-8') as fh:
        fh.write(new)
    print('wrote static/css/styles.css tokens')
    return 0


if __name__ == '__main__':
    sys.exit(main())
