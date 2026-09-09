"""Génère les icônes PNG de l'extension (16, 48, 128 px).

Icône : fond rouge arrondi + flèche blanche vers le bas (téléchargement).
Génère des PNG valides sans dépendance externe (uniquement stdlib).
"""

import os
import struct
import zlib

OUT = os.path.join(os.path.dirname(__file__), "extension", "icons")
os.makedirs(OUT, exist_ok=True)

RED = (229, 57, 53, 255)
WHITE = (255, 255, 255, 255)
TRANSPARENT = (0, 0, 0, 0)


def make_icon(size):
    """Rend une image RGBA de `size` x `size`."""
    pixels = [[TRANSPARENT] * size for _ in range(size)]
    radius = size * 0.22
    cx = cy = size / 2.0

    def inside_circle(x, y, r):
        return (x - cx) ** 2 + (y - cy) ** 2 <= r * r

    def in_button(x, y):
        # rectangle arrondi (bouton)
        r = radius
        if x < r or x >= size - r or y < r or y >= size - r:
            return False
        return True

    # Flèche (en proportions de la taille)
    def in_arrow(x, y):
        xf = x / size
        yf = y / size
        # tige verticale de la flèche (centrée, largeur 30%)
        stem_half = 0.10
        # tête triangulaire
        if 0.42 <= xf <= 0.58 and 0.28 <= yf <= 0.62:
            return True  # tige
        # tête : triangle descendant
        if 0.40 <= xf <= 0.60:
            # pente du triangle
            yp = (abs(xf - 0.5) / 0.10) * 0.34 + 0.62
            if 0.62 <= yf <= min(0.96, yp):
                return True
        return False

    for y in range(size):
        for x in range(size):
            if inside_circle(x, y, size / 2.0):
                if in_arrow(x + 0.5, y + 0.5):
                    pixels[y][x] = WHITE
                else:
                    pixels[y][x] = RED
            else:
                pixels[y][x] = TRANSPARENT
    return pixels


def write_png(path, pixels):
    size = len(pixels)
    raw = b"".join(
        b"\x00" + b"".join(struct.pack("BBBB", *p) for p in row) for row in pixels
    )

    def chunk(tag, data):
        payload = tag + data
        return (
            struct.pack(">I", len(data))
            + payload
            + struct.pack(">I", zlib.crc32(payload) & 0xFFFFFFFF)
        )

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 9))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)


for s in (16, 48, 128):
    write_png(os.path.join(OUT, f"icon{s}.png"), make_icon(s))
    print(f"icône {s}px générée")
