"""Rehace el icono de la app: «del horizontal al vertical» (un Short que sale de una partida).

Uso (desde src/):
    py tools/icono_app.py

Lo dibuja con Pillow y numpy (al doble de tamaño y reducido, para bordes suaves) y escribe en
`shorts_app/ui/resources/app/` el `icono.png` (1024 px) y el `gameplay-studio.ico` (16 a 256 px) que usan
la ventana, la barra de tareas, el acceso directo y el .exe. Elegido por Rezi el 20 dic.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

FOLDER = Path(__file__).resolve().parents[1] / "shorts_app" / "ui" / "resources" / "app"
ICO_SIZES = (256, 128, 64, 48, 32, 24, 16)
S = 2048           # se dibuja al doble y se reduce: bordes suaves


def grad(c1, c2, angle=45, size=(S, S), c3=None):
    w, h = size
    y, x = np.mgrid[0:h, 0:w]
    a = math.radians(angle)
    t = (x / w * math.cos(a) + y / h * math.sin(a)) / (abs(math.cos(a)) + abs(math.sin(a)))
    t = np.clip(t, 0, 1)[..., None]
    c1, c2 = np.array(c1, float), np.array(c2, float)
    if c3 is None:
        img = c1 * (1 - t) + c2 * t
    else:
        c3 = np.array(c3, float)
        img = np.where(t < .5, c1 * (1 - t * 2) + c2 * t * 2, c2 * (2 - t * 2) + c3 * (t * 2 - 1))
    return Image.fromarray(img.astype(np.uint8), "RGB").convert("RGBA")

def radial(color, center, radius, alpha=255):
    y, x = np.mgrid[0:S, 0:S]
    d = np.sqrt((x - center[0]) ** 2 + (y - center[1]) ** 2) / radius
    a = np.clip(1 - d, 0, 1) ** 2 * alpha
    img = np.zeros((S, S, 4), np.uint8); img[..., :3] = color; img[..., 3] = a.astype(np.uint8)
    return Image.fromarray(img, "RGBA")

def mask(draw_fn):
    m = Image.new("L", (S, S), 0); draw_fn(ImageDraw.Draw(m)); return m

def layer(fill, m):
    out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    src = fill if isinstance(fill, Image.Image) else Image.new("RGBA", (S, S), fill)
    out.paste(src, (0, 0), m); return out

def shadow(m, offset=(0, 40), blur=60, alpha=150):
    sh = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    a = ImageChops.offset(m, *offset).filter(ImageFilter.GaussianBlur(blur)).point(lambda v: v * alpha // 255)
    sh.putalpha(a); return sh

def rot_poly(pts, deg, c):
    a = math.radians(deg); ca, sa = math.cos(a), math.sin(a)
    return [(c[0] + (x - c[0]) * ca - (y - c[1]) * sa, c[1] + (x - c[0]) * sa + (y - c[1]) * ca) for x, y in pts]

def rrect_poly(x0, y0, x1, y1, r, n=12):
    pts = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        for i in range(n + 1):
            a = math.radians(a0 + 90 * i / n); pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts

def round_tri(cx, cy, size, r):
    """Play con esquinas redondeadas (apunta a la derecha)."""
    pts = [(cx - size * .42, cy - size * .5), (cx + size * .5, cy), (cx - size * .42, cy + size * .5)]
    out = []
    for i in range(3):
        p0, p1, p2 = pts[i - 1], pts[i], pts[(i + 1) % 3]
        v1 = np.subtract(p0, p1); v1 /= np.linalg.norm(v1)
        v2 = np.subtract(p2, p1); v2 /= np.linalg.norm(v2)
        a = np.add(p1, v1 * r); b = np.add(p1, v2 * r)
        for k in range(9):
            t = k / 8
            q = (1 - t) ** 2 * a + 2 * (1 - t) * t * np.array(p1) + t * t * b
            out.append(tuple(q))
    return out

def card(bg):
    m = mask(lambda d: d.rounded_rectangle([0, 0, S - 1, S - 1], 460, fill=255))
    out = Image.new("RGBA", (S, S), (0, 0, 0, 0)); out.paste(bg, (0, 0), m); return out, m


def comp(base, *layers):
    for l in layers: base = Image.alpha_composite(base, l)
    return base

def draw():
    # --- 1 · Del horizontal al vertical ----------------------------------------------------
    bg = grad((22, 14, 58), (92, 33, 170), 60)
    bg = comp(bg, radial((255, 70, 160), (1500, 1600), 1300, 120))
    img, M = card(bg)
    # el gameplay horizontal (detrás)
    wide = (300, 640, 1748, 1456)
    wm = mask(lambda d: d.rounded_rectangle(wide, 90, fill=255))
    inner = mask(lambda d: d.rounded_rectangle((wide[0] + 34, wide[1] + 34, wide[2] - 34, wide[3] - 34), 60, fill=255))
    img = comp(img, layer((255, 255, 255, 48), wm), layer((20, 12, 50, 255), inner))
    # montañas del juego, tenues
    hills = mask(lambda d: d.polygon([(334, 1422), (334, 1250), (560, 1060), (760, 1240), (980, 1000), (1300, 1300),
                                      (1500, 1150), (1714, 1330), (1714, 1422)], fill=255))
    img = comp(img, layer((255, 255, 255, 26), ImageChops.multiply(hills, inner)))
    img = comp(img, layer((255, 255, 255, 40), mask(lambda d: d.ellipse((1380, 780, 1500, 900), fill=255))))
    # el Short vertical que sale (delante, girado)
    c = (1024, 1024)
    vp = rot_poly(rrect_poly(760, 330, 1288, 1718, 96), -9, c)
    vm = mask(lambda d: d.polygon(vp, fill=255))
    img = comp(img, shadow(vm, (30, 60), 70, 170))
    img = comp(img, layer(grad((255, 62, 130), (255, 176, 59), 80), vm))
    shine = mask(lambda d: d.polygon(rot_poly([(760, 330), (1288, 330), (1288, 700), (760, 980)], -9, c), fill=255))
    img = comp(img, layer((255, 255, 255, 34), ImageChops.multiply(shine, vm)))
    tri = rot_poly(round_tri(1050, 1024, 380, 46), -9, c)
    tm = mask(lambda d: d.polygon(tri, fill=255))
    img = comp(img, shadow(tm, (0, 16), 20, 90), layer((255, 255, 255, 255), tm))
    return img, M


def main() -> int:
    img, rounded = draw()
    img.putalpha(ImageChops.multiply(img.getchannel("A"), rounded))
    icon = img.resize((1024, 1024), Image.LANCZOS)
    icon.save(FOLDER / "icono.png")
    icon.save(FOLDER / "gameplay-studio.ico", sizes=[(s, s) for s in ICO_SIZES])
    print(f"Listo: {FOLDER / 'icono.png'} y gameplay-studio.ico")
    return 0


if __name__ == "__main__":
    sys.exit(main())
