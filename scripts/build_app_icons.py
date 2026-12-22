#!/usr/bin/env python3
"""Draw the install icons in static/icons (ADR-081): 道 in cream on Dojo vermilion.

    python scripts/build_app_icons.py path/to/ShipporiMincho-Bold.ttf static/icons

The font is not in the repo: any Shippori Mincho Bold file (Google Fonts, OFL)
works, or a subset holding only 道. Needs Pillow.
"""
import argparse

A, B, CREAM = (0xD2, 0x4A, 0x2C), (0xA8, 0x30, 0x1B), (0xFF, 0xF3, 0xE6)

def grad(n):
    from PIL import Image
    im = Image.new('RGB', (n, n))
    px = im.load()
    for y in range(n):
        for x in range(n):
            t = (x * 0.5 + y * 0.866) / (n * 1.366)
            px[x, y] = tuple(round(A[i] * (1 - t) + B[i] * t) for i in range(3))
    return im

def icon(font, n, maskable=False, rounded=True):
    from PIL import Image, ImageDraw, ImageFont
    im = grad(n).convert('RGBA')
    d = ImageDraw.Draw(im)
    s = 0.8 if maskable else 1.0  # maskable: keep the art in the middle 80%
    pad = n * (1 - s) / 2
    inset = pad + n * s * 0.09
    d.rounded_rectangle([inset, inset, n - inset, n - inset], radius=n * s * 0.14,
                        outline=CREAM + (140,), width=max(2, round(n * s * 0.02)))
    f = ImageFont.truetype(font, round(n * s * 0.56))
    d.text((n / 2, n / 2 + n * s * 0.02), '道', font=f, fill=CREAM + (255,), anchor='mm')
    if rounded and not maskable:
        m = Image.new('L', (n, n), 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, n - 1, n - 1], radius=n * 0.22, fill=255)
        im.putalpha(m)
    return im


def main(argv=None):
    parser = argparse.ArgumentParser(description='Draw the install icons.')
    parser.add_argument('font', help='path to a Shippori Mincho Bold .ttf')
    parser.add_argument('out', nargs='?', default='static/icons', help='output folder (default %(default)s)')
    args = parser.parse_args(argv)
    font, out = args.font, args.out
    icon(font, 192).save(f'{out}/icon-192.png', optimize=True)
    icon(font, 512).save(f'{out}/icon-512.png', optimize=True)
    icon(font, 512, maskable=True).save(f'{out}/icon-maskable-512.png', optimize=True)
    icon(font, 180, rounded=False).convert('RGB').save(f'{out}/apple-touch-icon.png', optimize=True)
    icon(font, 64).save(f'{out}/favicon-64.png', optimize=True)
    print('ok')


if __name__ == '__main__':
    main()
