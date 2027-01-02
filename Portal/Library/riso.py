"""An author's photo as a two-colour print, for the author page.

Two dot screens, blue for the shadows and pink across the whole picture, on
off-white paper. It also makes a small or soft photo look deliberate.
"""

import io
import math

from PIL import Image, ImageChops, ImageDraw, ImageOps

PAPER, BLUE, PINK = (243, 239, 228), (31, 69, 200), (255, 79, 139)
SIZE = (600, 750)
_CELL = 7
_SMOOTH = 2          # dots are drawn this much bigger, then scaled down


def _screen(gray, angle, colour, strength, offset):
    """One ink: a dot in each cell of a rotated grid, bigger where darker."""
    width, height = gray.size
    plate = Image.new("RGB", (width * _SMOOTH, height * _SMOOTH), "white")
    draw = ImageDraw.Draw(plate)
    cos, sin = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    reach = int(math.hypot(width, height) // _CELL) + 2
    pixels = gray.load()
    for i in range(-reach, reach):
        for j in range(-reach, reach):
            x = width / 2 + (i * cos - j * sin) * _CELL
            y = height / 2 + (i * sin + j * cos) * _CELL
            if not (0 <= x < width and 0 <= y < height):
                continue
            ink = strength(1 - pixels[int(x), int(y)] / 255)
            if ink <= 0.02:
                continue
            radius = _CELL * 0.72 * math.sqrt(min(1, ink)) * _SMOOTH
            cx, cy = (x + offset[0]) * _SMOOTH, (y + offset[1]) * _SMOOTH
            draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius),
                         fill=colour)
    return plate.resize(gray.size, Image.LANCZOS)


def print_portrait(raw):
    """-> JPEG bytes of the photo in ``raw``, cropped to the page's frame, or
    None if it isn't a picture."""
    try:
        gray = ImageOps.grayscale(Image.open(io.BytesIO(raw)).convert("RGB"))
    except Exception:
        return None
    # Keep more of the top, where the face is.
    gray = ImageOps.fit(gray, SIZE, Image.LANCZOS, centering=(0.5, 0.25))
    gray = ImageOps.autocontrast(gray, cutoff=2)
    blue = _screen(gray, 15, BLUE, lambda k: (k - 0.28) / 0.6, (0, 0))
    # The second ink sits a little off register, as a real print would.
    pink = _screen(gray, 75, PINK,
                   lambda k: min(1, k * 1.15) * 0.8 if k > 0.08 else 0, (4, 3))
    sheet = ImageChops.multiply(Image.new("RGB", SIZE, PAPER), pink)
    out = io.BytesIO()
    ImageChops.multiply(sheet, blue).save(out, format="JPEG", quality=82)
    return out.getvalue()
