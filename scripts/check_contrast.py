#!/usr/bin/env python3
"""Measure the colour contrast of every theme as the .ld-* components use it (TASK-981).

Reads the token blocks from static/css/styles.css and the text/background pairs
from the .ld-* rules of the stylesheets, then measures each pair in the default
light, default dark, the named themes and the paper cards of the dark themes.
Text must reach 4.5:1; a filled control or the focus outline against the page,
3:1. Exit 1 when anything falls short.

    python scripts/check_contrast.py           # failures and the lowest ratios
    python scripts/check_contrast.py --table   # every pair, as a Markdown table

scripts/build_theme_tokens.py checks the colours it writes; this checks what the
stylesheets do with them, so a new rule that puts one token on another is caught.
"""
import argparse
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOKENS = os.path.join(ROOT, 'static', 'css', 'styles.css')
SHEETS = [TOKENS] + sorted(glob.glob(os.path.join(ROOT, 'static', 'css', 'redesign', '*.css'))
                           + glob.glob(os.path.join(ROOT, 'static', 'css', 'pages', '*.css')))
TEXT, BOUNDARY = 4.5, 3.0
TYPES = ('listen', 'read', 'dict')
#: A colour set with no background in the same rule sits on the page or a card.
GROUNDS = ('--bg', '--surface')
#: Controls filled with a token against the page. --brand is also the focus outline.
BOUNDARIES = [(fg, bg) for fg in ('--brand', '--good', '--bad', '--ink') for bg in GROUNDS]


def _comments_out(css):
    return re.sub(r'/\*.*?\*/', '', css, flags=re.S)


def used_pairs(sheets=SHEETS):
    """``[(text token, background token)]`` of the .ld-* rules."""
    pairs = set()
    for path in sheets:
        with open(path, encoding='utf-8') as fh:
            css = _comments_out(fh.read())
        for selector, body in re.findall(r'([^{}]+)\{([^{}]*)\}', css):
            if '.ld-' not in selector:
                continue
            fg = re.findall(r'(?:^|;)\s*color\s*:\s*var\((--[\w-]+)', body)
            bg = re.findall(r'(?:^|;)\s*background(?:-color)?\s*:\s*var\((--[\w-]+)', body)
            if fg and bg:
                pairs.add((fg[-1], bg[-1]))
            elif fg:
                pairs.update((fg[-1], ground) for ground in GROUNDS)
    expanded = set()
    for fg, bg in pairs:
        # --tl-type is whichever test type the row is.
        for kind in TYPES:
            expanded.add((fg.replace('--tl-type', f'--type-{kind}'), bg.replace('--tl-type', f'--type-{kind}')))
    expanded.update((f'--type-{k}', ground) for k in TYPES for ground in (f'--type-{k}-wash', '--surface'))
    return sorted(expanded)


def themes(css):
    """``{name: {token: value}}``, each with everything it inherits."""
    blocks = {}
    generated = css[css.index('GENERATED-TOKENS:START'):css.index('GENERATED-TOKENS:END')]
    for selector, body in re.findall(r'(:root[^{}]*)\{([^{}]*)\}', _comments_out(generated.split('*/', 1)[1])):
        blocks[' '.join(selector.split())] = dict(re.findall(r'(--[\w-]+)\s*:\s*([^;]+);', body))
    base = {}
    for selector, body in re.findall(r'(?:^|\})\s*(:root)\s*\{([^{}]*)\}', _comments_out(css)):
        base.update(re.findall(r'(--[\w-]+)\s*:\s*([^;]+);', body))
    out = {}
    for selector, tokens in blocks.items():
        found = re.search(r"data-theme='(\w+)'", selector)
        theme = found.group(1) if found else 'default'
        dark = "data-scheme='dark'" in selector
        paper = '.ld-paper' in selector
        light_key = ':root' if theme == 'default' else f":root[data-theme='{theme}']"
        merged = {**base, **blocks.get(':root', {}), **blocks.get(light_key, {})}
        if dark:
            own = (":root[data-scheme='dark']:not([data-theme])" if theme == 'default'
                   else f"{light_key}[data-scheme='dark']")
            merged.update(blocks.get(own, {}))
        merged.update(tokens)
        name = f'{theme} {"dark" if dark else "light"}' + (' paper' if paper else '')
        out[name] = merged
    return out


def colour(tokens, name, over=None):
    """``(r, g, b)`` of a token, with any transparency laid over ``over``."""
    value = tokens[name].strip()
    ref = re.match(r'var\((--[\w-]+)', value)
    if ref:
        return colour(tokens, ref.group(1), over)
    if value.startswith('#'):
        h = value[1:]
        h = ''.join(c * 2 for c in h) if len(h) == 3 else h
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    parts = re.match(r'rgb\(\s*(\d+)\s+(\d+)\s+(\d+)\s*(?:/\s*([\d.]+)%)?\)', value)
    if not parts:
        raise ValueError(f'{name}: not a colour: {value}')
    rgb = tuple(int(x) for x in parts.groups()[:3])
    alpha = float(parts.group(4) or 100) / 100
    if alpha < 1 and over:
        rgb = tuple(round(c * alpha + o * (1 - alpha)) for c, o in zip(rgb, over))
    return rgb


def ratio(a, b):
    def lum(c):
        r, g, bl = (v / 255 / 12.92 if v / 255 <= 0.03928 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in c)
        return 0.2126 * r + 0.7152 * g + 0.0722 * bl
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def measure(css, pairs):
    """``[(theme, kind, fg, bg, ratio, minimum)]`` for every pair each theme defines."""
    rows = []
    for theme, tokens in themes(css).items():
        for kind, wanted, minimum in (('text', pairs, TEXT), ('boundary', BOUNDARIES, BOUNDARY)):
            for fg, bg in wanted:
                if fg not in tokens or bg not in tokens:
                    continue
                ground = colour(tokens, bg, colour(tokens, '--surface'))
                rows.append((theme, kind, fg, bg, ratio(colour(tokens, fg, ground), ground), minimum))
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description='Measure the contrast of every theme.')
    parser.add_argument('--table', action='store_true', help='print every pair as a Markdown table')
    args = parser.parse_args(argv)
    with open(TOKENS, encoding='utf-8') as fh:
        rows = measure(fh.read(), used_pairs())
    failures = [r for r in rows if r[4] < r[5]]
    if args.table:
        names = list(dict.fromkeys(r[0] for r in rows))
        print('| Text / fill | On | Need | ' + ' | '.join(names) + ' |')
        print('|' + '---|' * (len(names) + 3))
        by_pair = {}
        for theme, kind, fg, bg, value, minimum in rows:
            by_pair.setdefault((fg, bg, minimum), {})[theme] = value
        for (fg, bg, minimum), values in by_pair.items():
            cells = ' | '.join(f'{values[n]:.2f}' if n in values else '-' for n in names)
            print(f'| `{fg}` | `{bg}` | {minimum} | {cells} |')
    for theme, kind, fg, bg, value, minimum in failures:
        print(f'FAIL {theme}: {kind} {fg} on {bg} = {value:.2f} (needs {minimum})')
    if not args.table:
        print(f'{len(rows)} pairs measured in {len({r[0] for r in rows})} themes, {len(failures)} under the minimum')
        for theme, kind, fg, bg, value, minimum in sorted(rows, key=lambda r: r[4] - r[5])[:8]:
            print(f'  {value:.2f} (needs {minimum})  {theme}: {fg} on {bg}')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
