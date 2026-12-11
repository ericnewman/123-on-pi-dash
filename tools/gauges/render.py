"""Render photo-real vintage-style gauge layers, shared by the Pi (QML) and Mac (SwiftUI).

Each gauge becomes five PNGs, composited at runtime bottom→top:

    face.png          printed dial on crinkle-black paint (static)
    needle_shadow.png blurred needle silhouette  (rotated, then offset in screen space)
    needle.png        shaded pointer, pivot at image centre (rotated)
    cap.png           domed centre boss with its own contact shadow (static)
    glass.png         chrome bezel, bezel shadow on the face, glass glare (static)

plus assets/gauges/manifest.json describing scale geometry so apps map values to
angles exactly as printed. Light comes from the upper left.

    python tools/gauges/render.py            # all gauges -> assets/gauges/
    python tools/gauges/render.py --preview  # also composite previews
"""

from __future__ import annotations

import json
import math
import sys
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from scipy.ndimage import gaussian_filter

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "assets" / "gauges"
PREVIEWS = ROOT / "tools" / "gauges" / "previews"   # not shipped in the apps
FONT_DIR = ROOT / "assets" / "fonts"
FONT_NUM = FONT_DIR / "BarlowSemiCondensed-SemiBold.ttf"
FONT_TXT = FONT_DIR / "BarlowSemiCondensed-Medium.ttf"
FONT_LCD = FONT_DIR / "DSEG7Classic-Bold.ttf"

SS = 2                                    # supersampling factor for drawn geometry
LIGHT = np.array([-0.45, -0.65, 0.62])    # x right, y down, z toward viewer
LIGHT /= np.linalg.norm(LIGHT)

CREAM = (233, 226, 204)
# Owner-selectable colors (Settings → Gauge faces). The dial layer is a gray shading texture the
# apps multiply by the dial color; DIAL_REF is the paint level that maps to white in it. The ink
# layer is white and is multiplied by the number color (at night, also by the bulbs' tint).
DIAL_REF = 0.19
PALETTE = {
    "dial": [("black", "Black", (47, 48, 51)), ("ivory", "Ivory", (230, 222, 198)), ("silver", "Silver", (186, 188, 192)),
             ("green", "BRG", (28, 66, 44)), ("burgundy", "Burgundy", (92, 22, 28)), ("navy", "Navy", (26, 36, 78))],
    "ink": [("cream", "Cream", CREAM), ("white", "White", (245, 245, 242)), ("black", "Black", (24, 24, 24)),
            ("amber", "Amber", (238, 160, 48)), ("red", "Red", (214, 52, 40)), ("green", "Green", (150, 225, 150))],
}
MIN_CONTRAST = 3.0      # dial (at its average shading) against numbers; lower pairs aren't offered
DIAL_SHADE = 0.8        # the dial's average shading, for that contrast
RED = (196, 42, 32)
AMBER = (214, 150, 40)

# Proportions of the dial radius R (outer edge of bezel = 1.0)
BEZEL_IN = 0.86          # face/glass visible inside this
FACE_R = 0.875           # face disc extends slightly under the bezel

# LCD window in the lower face (× R, centre-relative). Sized to clear the needle at
# both ends of the sweep (it lies on |x| = y there) and the end numerals.
LCD_CY, LCD_W, LCD_H, LCD_RR = 0.405, 0.44, 0.20, 0.03
# The small gauges' window: lower and larger, so the digits read from the driver's seat (Eric,
# 2026-11-29). Its top corners stay inside the needle's end positions and clear of the end numerals.
SMALL_LCD = (0.58, 0.64, 0.30)          # cy, w, h × R
LCD_BG = (0.60, 0.64, 0.56)            # backlit grey-green
LCD_INK = (24, 28, 22)                 # active segments
LCD_GHOST_ALPHA = 0.07                 # unlit segments, faintly visible

# Night: faces lit from behind by two bulbs low in the case; printing glows, paint and
# chrome nearly vanish. Warm incandescent tint (change here for e.g. a green glow).
NIGHT_TINT = (1.0, 0.70, 0.36)
NIGHT_BULBS = ((-0.42, 0.55), (0.42, 0.55))   # × R, behind the face


@dataclass
class Zone:
    start: float
    end: float
    color: tuple[int, int, int]


@dataclass
class GaugeSpec:
    id: str
    size: int                         # final pixel diameter
    min: float
    max: float
    major: float
    minor_per_major: int
    label_div: float = 1.0
    labels: list[str] | None = None   # override numerals
    title: list[str] = field(default_factory=list)
    subtitle: str = ""
    zones: list[Zone] = field(default_factory=list)
    start_deg: float = -135.0         # 0° = 12 o'clock, clockwise positive
    sweep_deg: float = 270.0
    needle_len: float = 0.74          # × R
    rest: float | None = None         # where the needle sits with no data (default min)
    lcd_digits: int = 4               # digit cells (decimal point takes no cell)
    lcd_decimals: int = 0
    lcd_step: float = 1               # display rounding, e.g. 50 rpm
    lcd_box: tuple[float, float, float] = (LCD_CY, LCD_W, LCD_H)   # cy, w, h × R

    def lcd_text(self, v: float | None) -> str:
        """Right-aligned DSEG7 string; '!' is a blank cell, '-' shows no data."""
        if v is None:
            return self.lcd_ghost.replace("8", "-")
        # round half away from zero — same formula in QML (gauge.js) and Swift (GaugeManifest)
        q = math.floor(abs(v) / self.lcd_step + 0.5) * self.lcd_step
        t = f"{math.copysign(q, v) if q else 0.0:.{self.lcd_decimals}f}"
        cells = len(t.replace(".", ""))
        if cells > self.lcd_digits:                     # won't fit: show dashes like a real LCD
            return self.lcd_ghost.replace("8", "-")
        return "!" * (self.lcd_digits - cells) + t

    @property
    def lcd_ghost(self) -> str:
        return "8" * (self.lcd_digits - self.lcd_decimals) + ("." + "8" * self.lcd_decimals if self.lcd_decimals else "")

    def angle(self, v: float) -> float:
        f = (min(max(v, self.min), self.max) - self.min) / (self.max - self.min)
        return self.start_deg + f * self.sweep_deg


GAUGES = [
    GaugeSpec("tach", 1400, 0, 7000, 1000, 5, label_div=100,
              title=["R.P.M.", "× 100"],
              zones=[Zone(5500, 6000, AMBER), Zone(6000, 7000, RED)],
              lcd_digits=4, lcd_step=50),
    GaugeSpec("advance", 720, 0, 50, 10, 5, title=["ADVANCE"], subtitle="° B.T.D.C.",
              lcd_digits=3, lcd_decimals=1, lcd_step=0.1, lcd_box=SMALL_LCD),
    GaugeSpec("vacuum", 720, 0, 30, 5, 5, title=["VACUUM"], subtitle="IN. HG",
              lcd_digits=3, lcd_decimals=1, lcd_step=0.1, lcd_box=SMALL_LCD),
    GaugeSpec("volts", 720, 8, 16, 2, 4, title=["VOLTS"],
              zones=[Zone(8, 11.5, RED), Zone(15, 16, RED)],
              lcd_digits=3, lcd_decimals=1, lcd_step=0.1, lcd_box=SMALL_LCD),
    GaugeSpec("coil", 720, 0, 6, 1, 5, title=["COIL"], subtitle="AMPS",
              lcd_digits=2, lcd_decimals=1, lcd_step=0.1, lcd_box=SMALL_LCD),
    GaugeSpec("temp", 720, 0, 120, 20, 4, title=["TEMP"], subtitle="°C · 123 UNIT",
              zones=[Zone(95, 120, RED)], lcd_digits=3, lcd_box=SMALL_LCD),
]


# ---------------------------------------------------------------- utilities

def grid(n: int):
    """Pixel-centre coordinates normalised so the dial radius is 1."""
    c = (n - 1) / 2
    y, x = np.mgrid[0:n, 0:n].astype(np.float32)
    x, y = (x - c) / (n / 2), (y - c) / (n / 2)
    return x, y, np.hypot(x, y), np.arctan2(x, -y)   # theta: 0 at top, clockwise


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def to_img(rgb: np.ndarray, a: np.ndarray) -> Image.Image:
    """rgb is channels-first (3, n, n) or broadcastable to it; a is (n, n)."""
    rgb = np.broadcast_to(rgb, (3,) + a.shape)
    arr = np.dstack([np.clip(np.moveaxis(rgb, 0, -1), 0, 1), np.clip(a, 0, 1)])
    return Image.fromarray((arr * 255 + 0.5).astype(np.uint8), "RGBA")


def _lobe(r, d, sharp):
    d = np.asarray(d, np.float32) / np.linalg.norm(d)
    return np.clip(r[0] * d[0] + r[1] * d[1] + r[2] * d[2], 0, 1) ** sharp


def env_reflect(n):
    """Polished chrome: reflect the view ray off normal n into a studio-like environment
    (bright sky gradient, crisp horizon, mid-grey floor, two softboxes)."""
    nx, ny, nz = n
    # R = 2(N·V)N − V with V = (0,0,1)
    r = (2 * nz * nx, 2 * nz * ny, 2 * nz * nz - 1)
    up = -r[1]                                      # image y points down
    sky = np.stack([0.62 + 0.30 * up, 0.66 + 0.28 * up, 0.72 + 0.24 * up])
    floor = np.stack([0.22 + 0.10 * up, 0.21 + 0.09 * up, 0.20 + 0.08 * up])
    horizon = smoothstep(-0.04, 0.04, up + 0.06 * r[0])   # slightly tilted horizon line
    col = floor * (1 - horizon) + sky * horizon
    dark_band = np.exp(-((up + 0.10) / 0.05) ** 2) * 0.12   # dark line just below horizon
    col = col - dark_band
    key = _lobe(r, LIGHT, 60) * 1.6                          # key softbox (upper left)
    fill = _lobe(r, (0.75, -0.25, 0.6), 30) * 0.45           # small fill (right)
    return col + key + fill, r


def chrome_ring(r, ux, uy, profile):
    """Shade an axisymmetric chrome surface whose height over radius is `profile(r)`."""
    h = profile(r)
    dr = 1e-3
    dh = (profile(r + dr) - profile(r - dr)) / (2 * dr)
    nr, nz = -dh, np.ones_like(dh)
    norm = np.sqrt(nr ** 2 + nz ** 2)
    col, _ = env_reflect((nr / norm * ux, nr / norm * uy, nz / norm))
    return col * np.array([1.0, 0.99, 0.97], np.float32)[:, None, None], h


# ---------------------------------------------------------------- layers

def backlight(x, y):
    """Uneven glow of bulbs behind the face, normalised to ~1 near a bulb."""
    g = sum(np.exp(-((x - bx) ** 2 + (y - by) ** 2) / 0.30) for bx, by in NIGHT_BULBS)
    return np.clip(0.45 + 0.55 * g, 0, 1.1)


def render_face(g: GaugeSpec) -> tuple[Image.Image, Image.Image]:
    """(day, night) faces sharing the same printed artwork."""
    n = g.size * SS
    x, y, r, th = grid(n)
    rng = np.random.default_rng(7)

    # crinkle paint: multi-scale height noise → normals → subtle Lambert shading
    h = sum(gaussian_filter(rng.standard_normal((n, n)).astype(np.float32), s) * w
            for s, w in ((1.2 * SS, 0.6), (3 * SS, 1.0), (9 * SS, 0.6)))
    h /= h.std() + 1e-6
    gy, gx = np.gradient(h * 0.012)
    nz = 1 / np.sqrt(1 + gx ** 2 + gy ** 2)
    lam = np.clip((-gx * LIGHT[0] - gy * LIGHT[1] + LIGHT[2]) * nz, 0, 1)
    base = 0.115 + 0.05 * (lam - LIGHT[2])
    # broad falloff: lighter toward the light, darker at the rim
    vign = 1.0 - 0.45 * smoothstep(0.30, FACE_R, r) + 0.22 * (-x * 0.5 - y * 0.6)
    rgb = np.stack([base * 0.98, base, base * 1.06]) * vign
    face = to_img(rgb, smoothstep(FACE_R + 0.004, FACE_R - 0.004, r))

    # printed artwork on a separate layer, then given ink texture
    ink = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(ink)
    R = n / 2
    C = (R, R)

    def pt(deg, rho):
        a = math.radians(deg)
        return (C[0] + rho * R * math.sin(a), C[1] - rho * R * math.cos(a))

    def quad(deg, r0, r1, w, color):
        a, perp = math.radians(deg), math.radians(deg + 90)
        dx, dy = math.sin(perp) * w * R / 2, -math.cos(perp) * w * R / 2
        p0, p1 = pt(deg, r0), pt(deg, r1)
        d.polygon([(p0[0] - dx, p0[1] - dy), (p1[0] - dx, p1[1] - dy),
                   (p1[0] + dx, p1[1] + dy), (p0[0] + dx, p0[1] + dy)], fill=color)

    # coloured sectors: band just inside the tick ring, on their own layer so the number
    # color doesn't recolor them
    zones = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    dz = ImageDraw.Draw(zones)
    for z in g.zones:
        a0, a1 = g.angle(z.start), g.angle(z.end)
        bbox = [C[0] - 0.80 * R, C[1] - 0.80 * R, C[0] + 0.80 * R, C[1] + 0.80 * R]
        dz.arc(bbox, a0 - 90, a1 - 90, fill=z.color + (255,), width=int(0.055 * R))

    # thin scale arc
    bbox = [C[0] - 0.805 * R, C[1] - 0.805 * R, C[0] + 0.805 * R, C[1] + 0.805 * R]
    d.arc(bbox, g.start_deg - 90, g.start_deg + g.sweep_deg - 90, fill=CREAM + (255,), width=max(2, int(0.006 * R)))

    steps = round((g.max - g.min) / g.major) * g.minor_per_major
    half = g.minor_per_major // 2 if g.minor_per_major % 2 == 0 else None
    for i in range(steps + 1):
        v = g.min + i * g.major / g.minor_per_major
        a = g.angle(v)
        if i % g.minor_per_major == 0:
            quad(a, 0.80, 0.665, 0.026, CREAM + (255,))
        elif half and i % g.minor_per_major == half:
            quad(a, 0.80, 0.72, 0.014, CREAM + (255,))
        else:
            quad(a, 0.80, 0.75, 0.010, CREAM + (255,))

    fnum = ImageFont.truetype(str(FONT_NUM), int(0.15 * R))
    for k in range(round((g.max - g.min) / g.major) + 1):
        v = g.min + k * g.major
        label = g.labels[k] if g.labels else f"{v / g.label_div:g}"
        cx, cy = pt(g.angle(v), 0.52)
        d.text((cx, cy), label, font=fnum, fill=CREAM + (255,), anchor="mm")

    ftitle = ImageFont.truetype(str(FONT_TXT), int(0.085 * R))
    for j, line in enumerate(g.title):
        d.text((C[0], C[1] - 0.30 * R + j * 0.10 * R), line, font=ftitle, fill=CREAM + (235,), anchor="mm")
    if g.subtitle:
        fsub = ImageFont.truetype(str(FONT_TXT), int(0.07 * R))
        d.text((C[0], C[1] - 0.30 * R + len(g.title) * 0.10 * R), g.subtitle, font=fsub,
               fill=CREAM + (200,), anchor="mm")

    # ink isn't perfectly flat: modulate alpha slightly with low-frequency noise
    mottle = 0.90 + 0.10 * np.clip(gaussian_filter(rng.standard_normal((n, n)).astype(np.float32), 2 * SS) * 4, -1, 1)

    def mottled(im):
        a = np.asarray(im, dtype=np.float32) / 255
        a[..., 3] *= mottle
        return Image.fromarray((a * 255).astype(np.uint8), "RGBA")
    ink, zones = mottled(ink), mottled(zones)

    disk = smoothstep(FACE_R + 0.004, FACE_R - 0.004, r)
    lcd = lcd_window(n, x, y, box=g.lcd_box)
    print_day = Image.alpha_composite(lcd, zones)
    day = Image.alpha_composite(Image.alpha_composite(face, print_day), ink)
    # color-able layers: gray dial shading, and the printing in white
    shade = np.clip(base * vign / DIAL_REF, 0, 1)
    dial = to_img(np.stack([shade] * 3), disk)
    ink_white = np.asarray(ink).copy()
    ink_white[..., :3] = 255
    ink_white = Image.fromarray(ink_white, "RGBA")

    # night: dark paint with a faint glow through it, emissive ink with a soft bloom
    tint = np.array(NIGHT_TINT, np.float32)[:, None, None]
    glow = backlight(x, y)
    paint = (0.010 + 0.024 * glow) * tint * (1 - 0.45 * smoothstep(0.35, FACE_R, r))
    base = Image.alpha_composite(to_img(paint, disk), lcd_window(n, x, y, night=True, box=g.lcd_box))
    b = np.asarray(base, np.float32) / 255

    def lit(layer):
        """Emission and bloom of printing lit from behind: (rgb, alpha) arrays."""
        la = np.asarray(layer, np.float32) / 255
        a = la[..., 3]
        emis = np.moveaxis(la[..., :3], -1, 0) * (0.35 + 0.65 * tint) * glow * 0.95
        bloom = np.stack([gaussian_filter(c * a, 0.012 * n / 2) for c in emis]) * 0.55
        return emis, a, bloom

    both = Image.alpha_composite(zones, ink)
    emis, a, bloom = lit(both)
    rgb = np.moveaxis(b[..., :3], -1, 0) * (1 - a) + emis * a
    night = to_img(rgb + bloom, disk)
    # night layers: paint, LCD and lit zones together; the numbers as white light, colored by the app
    ze, za, zb = lit(zones)
    print_night = to_img(np.moveaxis(b[..., :3], -1, 0) * (1 - za) + ze * za + zb, disk)
    ia = (np.asarray(ink, np.float32) / 255)[..., 3]
    level = ia * glow * 0.95
    ink_night = Image.fromarray(np.dstack([np.full((n, n), 255, np.uint8)] * 3 + [
        (np.clip(level + gaussian_filter(level, 0.012 * n / 2) * 0.55, 0, 1) * disk * 255).astype(np.uint8)]), "RGBA")
    out = (day, night, dial, print_day, ink_white, print_night, ink_night)
    return tuple(im.resize((g.size, g.size), Image.LANCZOS) for im in out)


def _rrect_sdf(x, y, cx, cy, w, h, rr):
    qx, qy = np.abs(x - cx) - w / 2 + rr, np.abs(y - cy) - h / 2 + rr
    return np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - rr


def lcd_window(n, x, y, night: bool = False, box=(LCD_CY, LCD_W, LCD_H)) -> Image.Image:
    """Recessed LCD: bevelled black frame, inner wall shading, backlit panel with the
    frame's shadow falling across its upper-left edge."""
    cy, w, h = box
    frame_w = 0.022
    d = _rrect_sdf(x, y, 0, cy, w, h, LCD_RR)
    gy, gx = np.gradient(d)
    gn = np.hypot(gx, gy) + 1e-9
    ox, oy = gx / gn, gy / gn                          # outward normal of the outline
    # frame: inner wall slopes down toward the panel → normal tilts outward-facing
    wall = (d > 0) & (d < frame_w)
    t = np.clip(d / frame_w, 0, 1)
    tilt = 0.85 * (1 - t)                              # steep near the panel, flat at the outer lip
    nx, ny = -ox * tilt, -oy * tilt
    nz = np.sqrt(np.clip(1 - nx ** 2 - ny ** 2, 0, 1))
    lam = np.clip(nx * LIGHT[0] + ny * LIGHT[1] + nz * LIGHT[2], 0, 1)
    frame_rgb = (0.03 + 0.16 * lam ** 2) * (0.2 if night else 1.0)
    # panel: backlight brighter in the middle, faint mottling, frame shadow
    panel = d <= 0
    bg = np.array(LCD_BG, np.float32)[:, None, None]
    if night:   # dim LCD backlight
        bg = bg * 0.55 * (0.6 + 0.4 * np.array(NIGHT_TINT, np.float32)[:, None, None])
    lx, ly = x / (w / 2), (y - cy) / (h / 2)
    glow = 1.0 - 0.10 * (lx ** 2) - 0.08 * (ly ** 2)
    shift = 0.012                                      # how far the frame shadow reaches
    d_sh = _rrect_sdf(x + LIGHT[0] * shift * 2, y + LIGHT[1] * shift * 2, 0, cy, w, h, LCD_RR)
    shade = 1 - 0.45 * smoothstep(-0.012, 0.004, d_sh)
    inner = 1 - 0.25 * smoothstep(-0.010, 0, d)        # soft vignette at the panel edge
    panel_rgb = bg * glow * shade * inner
    rgb = np.where(panel, panel_rgb, frame_rgb)
    a = smoothstep(frame_w + 0.002, frame_w - 0.002, d)
    return to_img(rgb, a)


def draw_lcd(img: Image.Image, g: GaugeSpec, value: float | None) -> None:
    """Draws the digits the way the apps do (ghost segments, active ink, a hair of shadow)."""
    S = img.size[0]
    R = S / 2
    m = lcd_metrics(g)
    font = ImageFont.truetype(str(FONT_LCD), round(m["font"] * S))
    right, cy = (0.5 + m["right"]) * S, (0.5 + m["cy"]) * S
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.text((right, cy), g.lcd_ghost, font=font, fill=LCD_INK + (int(255 * LCD_GHOST_ALPHA),), anchor="rm")
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).text((right + 0.004 * R, cy + 0.005 * R), g.lcd_text(value), font=font,
                            fill=(0, 0, 0, 70), anchor="rm")
    sh = sh.filter(ImageFilter.GaussianBlur(0.004 * R))
    d.text((right, cy), g.lcd_text(value), font=font, fill=LCD_INK + (235,), anchor="rm")
    img.alpha_composite(sh)
    img.alpha_composite(layer)


def lcd_metrics(g: GaugeSpec) -> dict:
    """LCD placement as fractions of the image size (image spans 2R), for the apps.

    Font size is the smaller of: digits ~60% of the panel height, or the ghost string
    fitting the panel width minus padding — measured with the real DSEG7 glyphs."""
    pad = 0.035                                        # × R, each side
    cy, w, h = g.lcd_box
    probe = ImageFont.truetype(str(FONT_LCD), 1000)
    l, t, r, b = probe.getbbox("8")
    digit_h_em = (b - t) / 1000
    width_em = probe.getlength(g.lcd_ghost) / 1000
    by_height = h * 0.60 / digit_h_em
    by_width = (w - 2 * pad) / width_em
    font_r = min(by_height, by_width)                  # font size in units of R
    return {"cy": cy / 2, "w": w / 2, "h": h / 2,
            "right": (w / 2 - pad) / 2, "font": round(font_r / 2, 5)}


def needle_mask(g: GaugeSpec, n: int) -> tuple[Image.Image, list[tuple[float, float]]]:
    """Tapered pointer with a short counterweight tail, pointing up, pivot at centre."""
    R = n / 2
    L, tail = g.needle_len * R, 0.20 * R
    w_base, w_tip, w_tail = 0.058 * R, 0.012 * R, 0.075 * R
    poly = [(R - w_tip / 2, R - L), (R + w_tip / 2, R - L),
            (R + w_base / 2, R), (R + w_tail / 2, R + tail * 0.8),
            (R, R + tail), (R - w_tail / 2, R + tail * 0.8), (R - w_base / 2, R)]
    m = Image.new("L", (n, n), 0)
    ImageDraw.Draw(m).polygon(poly, fill=255)
    return m, poly


def render_needle(g: GaugeSpec) -> tuple[Image.Image, Image.Image, Image.Image]:
    """(needle, shadow, night needle). At night the pointer is pale, lit by spill light."""
    n = g.size * SS
    m, _ = needle_mask(g, n)
    x, y, r, th = grid(n)
    # raised ridge along the axis: left half faces the light, right half falls away
    side = np.tanh(x * 90)                       # −1 left of axis, +1 right
    nx = side * 0.75
    nz = np.sqrt(1 - nx ** 2)
    lam = np.clip(nx * LIGHT[0] + nz * LIGHT[2], 0, 1)
    base = np.array(CREAM, dtype=np.float32)[:, None, None] / 255
    along = 0.92 + 0.08 * smoothstep(0.1, -0.7, y)  # slightly brighter toward the tip
    rgb = base * (0.55 + 0.55 * lam) * along
    # tail painted black
    tail = (y > 0.02).astype(np.float32)
    rgb = rgb * (1 - tail) + np.stack([0.08, 0.08, 0.085])[:, None, None] * tail * (0.7 + 0.5 * lam)
    alpha = np.asarray(m, dtype=np.float32) / 255
    needle = to_img(rgb, alpha).resize((g.size, g.size), Image.LANCZOS)
    tint = np.array(NIGHT_TINT, np.float32)[:, None, None]
    night = to_img(rgb * (0.30 + 0.25 * tint) * (1 - 0.6 * tail), alpha).resize((g.size, g.size), Image.LANCZOS)

    # soft shadow: silhouette, blurred; apps offset it away from the light
    sh = m.resize((g.size, g.size), Image.LANCZOS).filter(ImageFilter.GaussianBlur(g.size * 0.006))
    shadow = Image.new("RGBA", (g.size, g.size), (0, 0, 0, 0))
    shadow.putalpha(sh.point(lambda v: int(v * 0.85)))
    return needle, shadow, night


def render_cap(g: GaugeSpec, light: float = 1.0) -> Image.Image:
    n = g.size * SS
    x, y, r, th = grid(n)
    rc = 0.085
    t = np.clip(r / rc, 0, 1)
    nzs = np.sqrt(np.clip(1 - (t * 0.85) ** 2, 0, 1))
    nxs, nys = x / rc * 0.85, y / rc * 0.85
    norm = np.sqrt(nxs ** 2 + nys ** 2 + nzs ** 2)
    nxs, nys, nzs = nxs / norm, nys / norm, nzs / norm
    col, _ = env_reflect((nxs, nys, nzs))
    rgb = col * 0.22 + 0.02                         # dark satin-black chrome
    lam = np.clip(nxs * LIGHT[0] + nys * LIGHT[1] + nzs * LIGHT[2], 0, 1)
    rgb += (lam ** 30 * 0.6)[None]
    cap = to_img(rgb * light, smoothstep(rc + 0.003, rc - 0.003, r))
    # contact shadow under the cap (offset away from the light)
    sh = Image.new("L", (n, n), 0)
    off = (-LIGHT[0] * 0.02 * n / 2, -LIGHT[1] * 0.02 * n / 2)
    c = n / 2
    ImageDraw.Draw(sh).ellipse([c - rc * c + off[0], c - rc * c + off[1],
                                c + rc * c + off[0], c + rc * c + off[1]], fill=150)
    sh = sh.filter(ImageFilter.GaussianBlur(0.02 * c))
    out = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    out.putalpha(sh)
    out = Image.alpha_composite(out, cap)
    return out.resize((g.size, g.size), Image.LANCZOS)


def render_glass(g: GaugeSpec, light: float = 1.0) -> Image.Image:
    n = g.size * SS
    x, y, r, th = grid(n)
    rgb = np.zeros((3, n, n), np.float32)
    a = np.zeros((n, n), np.float32)

    # chrome bezel cross-section (height over radius): an inner lip rising from the
    # glass, a polished rounded crown, then a steep outer bevel down to the dash.
    ux, uy = x / np.maximum(r, 1e-6), y / np.maximum(r, 1e-6)

    def profile(rr):
        lip = 0.010 * smoothstep(BEZEL_IN, BEZEL_IN + 0.02, rr)
        crown_c, crown_w = 0.93, 0.055
        crown = 0.035 * np.sqrt(np.clip(1 - ((rr - crown_c) / crown_w) ** 2, 0, 1))
        bevel = -0.03 * smoothstep(0.975, 1.0, rr)
        return lip + crown + bevel

    col, _ = chrome_ring(r, ux, uy, profile)
    ring = smoothstep(BEZEL_IN - 0.002, BEZEL_IN + 0.002, r) * smoothstep(1.0, 0.996, r)
    grooves = 1 + 0.02 * np.sin(r * n * 1.3)          # faint turned-metal lines
    rgb += col * grooves * ring * light
    a += ring
    # dark seam where bezel, glass and crown meet
    seam = np.exp(-((r - BEZEL_IN) / 0.004) ** 2) * 0.85 + np.exp(-((r - 0.873) / 0.003) ** 2) * 0.35
    rgb *= 1 - seam
    a = np.maximum(a, np.minimum(seam, 1) * 0.95)

    # shadow cast by the bezel lip onto the face, deepest on the side facing the light
    inside = r < BEZEL_IN
    toward = np.clip(-(ux * LIGHT[0] + uy * LIGHT[1]) / np.hypot(LIGHT[0], LIGHT[1]), -1, 1)
    depth = 0.035 + 0.035 * (toward + 1) / 2
    shade = smoothstep(BEZEL_IN - depth, BEZEL_IN, r) * inside * (0.45 + 0.35 * (toward + 1) / 2)
    a = np.where(inside, np.maximum(a, shade), a)

    # glass: faint sheen, a soft window-shaped glare upper-left (rotated rounded box),
    # a thin bright crescent along the upper-left rim and a dim one lower-right.
    gl = 0.03
    c, s = math.cos(math.radians(-35)), math.sin(math.radians(-35))
    gx, gy = (x + 0.30) * c - (y + 0.38) * s, (x + 0.30) * s + (y + 0.38) * c
    window = smoothstep(0.30, 0.20, np.abs(gx) ** 4 / 0.30 ** 3 + np.abs(gy) ** 4 / 0.13 ** 3)
    window = gaussian_filter(window.astype(np.float32), 0.02 * n) * 0.13
    cres = np.exp(-((r - (BEZEL_IN - 0.03)) / 0.010) ** 2) * smoothstep(0.25, 0.95, toward) * 0.45
    lower = np.exp(-((r - (BEZEL_IN - 0.05)) / 0.02) ** 2) * smoothstep(0.3, 0.95, -toward) * 0.07
    white = (gl + window + cres + lower) * inside * light
    # composite white glare over the shadow (premultiplied 'over')
    a_out = white + a * (1 - white)
    rgb = (np.ones_like(rgb) * white + rgb * a[None] * (1 - white)) / np.maximum(a_out, 1e-6)
    img = to_img(rgb, a_out)
    return img.resize((g.size, g.size), Image.LANCZOS)


# ---------------------------------------------------------------- output

def shadow_offset(g: GaugeSpec) -> list[float]:
    """Screen-space shadow offset (fraction of size) — constant regardless of rotation."""
    k = 0.034
    return [round(-LIGHT[0] * k, 4), round(-LIGHT[1] * k, 4)]


def render(g: GaugeSpec, preview: bool) -> dict:
    d = OUT / g.id
    d.mkdir(parents=True, exist_ok=True)
    for old in ("cap.png", "glass.png"):
        (d / old).unlink(missing_ok=True)
    face, face_n, dial, print_day, ink, print_n, ink_n = render_face(g)
    for im, name in ((dial, "dial"), (print_day, "print"), (ink, "ink"), (print_n, "print_night"), (ink_n, "ink_night")):
        im.save(d / f"{name}.png", optimize=True)
    overlay = render_cap(g)                       # cap and glass never move: one layer
    overlay.alpha_composite(render_glass(g))
    overlay_n = render_cap(g, light=0.15)         # dark cabin: chrome and glare nearly gone
    overlay_n.alpha_composite(render_glass(g, light=0.12))
    needle, shadow, needle_n = render_needle(g)
    face.save(d / "face.png", optimize=True)
    overlay.save(d / "overlay.png", optimize=True)
    face_n.save(d / "face_night.png", optimize=True)
    overlay_n.save(d / "overlay_night.png", optimize=True)
    meta = {k: v for k, v in asdict(g).items() if k in ("id", "size", "min", "max", "start_deg", "sweep_deg")}
    # rotating layers are cropped to a strip around the pointer (≈90% less GPU fill)
    meta["needle"] = crop_pivoted(needle, d / "needle.png")
    meta["needle_shadow"] = crop_pivoted(shadow, d / "needle_shadow.png")
    night_needle = crop_pivoted(needle_n, d / "needle_night.png")
    assert {k: night_needle[k] for k in ("w", "h", "pivot_y")} == \
        {k: meta["needle"][k] for k in ("w", "h", "pivot_y")}, "night needle must share the day crop"
    meta["night"] = {"face": "face_night.png", "needle": "needle_night.png", "overlay": "overlay_night.png"}
    meta["layers"] = {"dial": "dial.png", "print": "print.png", "ink": "ink.png",
                      "print_night": "print_night.png", "ink_night": "ink_night.png"}
    _CROPS[(g.id, "needle")], _CROPS[(g.id, "needle_shadow")] = meta["needle"], meta["needle_shadow"]
    meta["rest"] = g.rest if g.rest is not None else g.min
    meta["shadow_offset"] = shadow_offset(g)
    meta["lcd"] = lcd_metrics(g) | {"digits": g.lcd_digits, "decimals": g.lcd_decimals, "step": g.lcd_step,
                                    "ghost": g.lcd_ghost, "ink": list(LCD_INK), "ghost_alpha": LCD_GHOST_ALPHA}
    span = g.max - g.min
    half = (round((g.min + g.max) / 2 / g.lcd_step) + 0.5) * g.lcd_step      # exact rounding tie
    samples = [None, g.min, g.max, g.min + span * 0.37, g.min + span * 0.5049, half,
               g.max * 10 + 999, -1.0, -0.04]
    meta["lcd_samples"] = [[v, g.lcd_text(v)] for v in samples]
    meta["angle_samples"] = [[v, g.angle(v)] for v in (g.min - 1, g.min, (g.min + g.max) / 2, g.max, g.max + 1)]
    if preview:
        for v in (g.min, (g.min + g.max) * 0.43, g.max * 0.9):
            composite(g, d, v).save(PREVIEWS / f"preview_{g.id}_{int(v)}.png")
    return meta


def crop_pivoted(im: Image.Image, path: Path) -> dict:
    """Crop a layer that rotates about the image centre to a box symmetric about the
    vertical axis; save it and return its size and pivot as fractions."""
    S = im.size[0]
    c = S / 2
    l, t, r, b = im.getchannel("A").getbbox()
    half = math.ceil(max(c - l, r - c)) + 2
    t, b = max(0, t - 2), min(S, b + 2)
    box = (int(c - half), t, int(c + half), b)
    im.crop(box).save(path, optimize=True)
    w, h = box[2] - box[0], box[3] - box[1]
    return {"file": path.name, "w": round(w / S, 5), "h": round(h / S, 5), "pivot_y": round((c - t) / h, 5)}


def place_pivoted(out: Image.Image, layer: Image.Image, meta: dict, ang: float, dx=0, dy=0) -> None:
    """Rotate a cropped layer about its pivot and composite it — what the apps do."""
    S = out.size[0]
    w, h = layer.size
    pad = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    pad.alpha_composite(layer, (round(S / 2 - w / 2), round(S / 2 - meta["pivot_y"] * h)))
    out.alpha_composite(pad.rotate(-ang, resample=Image.BICUBIC), (dx, dy))


def composite(g: GaugeSpec, d: Path, value: float | None, background=(12, 12, 13, 255),
              night: bool = False) -> Image.Image:
    """Same stacking the apps do — used for previews and as the reference look."""
    if (g.id, "needle") in _CROPS:                     # rendered in this run
        meta = {k: _CROPS[(g.id, k)] for k in ("needle", "needle_shadow")}
    else:
        meta = json.loads((OUT / "manifest.json").read_text())["gauges"][g.id]
    ang = g.angle(value if value is not None else (g.rest if g.rest is not None else g.min))
    out = Image.new("RGBA", (g.size, g.size), background or (0, 0, 0, 0))
    sfx = "_night" if night else ""
    out.alpha_composite(Image.open(d / f"face{sfx}.png"))
    draw_lcd(out, g, value)
    if not night:                                   # no front light at night → no needle shadow
        ox, oy = (round(o * g.size) for o in shadow_offset(g))
        place_pivoted(out, Image.open(d / "needle_shadow.png"), meta["needle_shadow"], ang, ox, oy)
    place_pivoted(out, Image.open(d / f"needle{sfx}.png"), meta["needle"], ang)
    out.alpha_composite(Image.open(d / f"overlay{sfx}.png"))
    return out


_CROPS: dict = {}   # (gauge id, layer) -> crop metadata from this run


LAMP_COLORS = {"off": ([0.30, 0.04, 0.03], False), "red": ([0.95, 0.10, 0.06], True),
               "amber": ([1.00, 0.56, 0.08], True),
               "blue": ([0.12, 0.42, 1.00], True),      # the demo
               "green": ([0.20, 1.00, 0.30], True)}     # live


def render_lamp(size: int = 200) -> dict[str, Image.Image]:
    """Faceted jewel warning lamp in a small chrome ring, one image per state."""
    n = size * SS
    x, y, r, th = grid(n)
    ux, uy = x / np.maximum(r, 1e-6), y / np.maximum(r, 1e-6)

    def profile(rr):
        return 0.08 * np.sqrt(np.clip(1 - ((rr - 0.86) / 0.14) ** 2, 0, 1))

    col, _ = chrome_ring(r, ux, uy, profile)
    ring = smoothstep(0.72, 0.725, r) * smoothstep(1.0, 0.99, r)
    # jewel: faceted dome — quantise the azimuth into 12 facets for sparkle
    facet = np.round(th / (math.pi / 6)) * (math.pi / 6)
    t = np.clip(r / 0.72, 0, 1)
    nx, ny = np.sin(facet) * t * 0.7, -np.cos(facet) * t * 0.7
    nz = np.sqrt(np.clip(1 - nx ** 2 - ny ** 2, 0, 1))
    lam = np.clip(nx * LIGHT[0] + ny * LIGHT[1] + nz * LIGHT[2], 0, 1)
    jewel = r < 0.72
    out = {}
    for name, (color, lit) in LAMP_COLORS.items():
        c = np.array(color, np.float32)[:, None, None]
        glow = (1.2 - 0.6 * t) if lit else (0.6 + 0.6 * lam)
        jrgb = c * glow + (lam ** 40) * (0.9 if not lit else 0.6)
        rgb = np.where(jewel, jrgb, col)
        a = np.maximum(ring, jewel.astype(np.float32))
        out[name] = to_img(rgb, a).resize((size, size), Image.LANCZOS)
    return out


CHECK_COLORS = {"off": ([0.26, 0.035, 0.03], False), "red": ([1.00, 0.12, 0.06], True)}


def render_check_lamp(size: int = 200) -> dict[str, Image.Image]:
    """Period warning lamp: the status lamp's chrome ring, a smooth frosted red lens with
    CHECK stamped dark into it (unlike the faceted status jewel, so the two aren't confused)."""
    n = size * SS
    x, y, r, th = grid(n)
    ux, uy = x / np.maximum(r, 1e-6), y / np.maximum(r, 1e-6)

    def profile(rr):
        return 0.08 * np.sqrt(np.clip(1 - ((rr - 0.86) / 0.14) ** 2, 0, 1))

    col, _ = chrome_ring(r, ux, uy, profile)
    ring = smoothstep(0.72, 0.725, r) * smoothstep(1.0, 0.99, r)
    t = np.clip(r / 0.72, 0, 1)
    nx, ny = x * 0.55 / 0.72, y * 0.55 / 0.72          # shallow dome
    nz = np.sqrt(np.clip(1 - nx ** 2 - ny ** 2, 0, 1))
    lam = np.clip(nx * LIGHT[0] + ny * LIGHT[1] + nz * LIGHT[2], 0, 1)
    jewel = r < 0.72
    stamp = Image.new("L", (n, n), 0)
    font = ImageFont.truetype(str(FONT_TXT), round(n * 0.17))
    ImageDraw.Draw(stamp).text((n / 2, n / 2), "CHECK", font=font, fill=255, anchor="mm")
    ink = np.asarray(stamp, np.float32) / 255
    out = {}
    for name, (color, lit) in CHECK_COLORS.items():
        c = np.array(color, np.float32)[:, None, None]
        glow = (1.25 - 0.55 * t ** 2) if lit else (0.55 + 0.6 * lam)        # frosted: soft, no facets
        lens = c * glow * (1 - (0.82 if lit else 0.55) * ink) + (lam ** 60) * 0.35
        rgb = np.where(jewel, lens, col)
        a = np.maximum(ring, jewel.astype(np.float32))
        out[name] = to_img(rgb, a).resize((size, size), Image.LANCZOS)
    return out


CHECK_LAMP = (46, 674, 56)   # x, y, diameter: the lower left corner, clear of the tachometer


def save_check_lamp(manifest: dict) -> None:
    """Renders only the check lamp, so the committed artwork isn't re-encoded."""
    for name, im in render_check_lamp().items():
        im.save(OUT / f"check_{name}.png", optimize=True)
    manifest["check_lamp"] = {"states": {k: f"check_{k}.png" for k in CHECK_COLORS},
                              "place": dict(zip(("cx", "cy", "diameter"), CHECK_LAMP))}


def render_fascia(w: int = 1920, h: int = 1080) -> Image.Image:
    """Black pebble-grain leather (or Naugahyde) dash panel, softly lit from the upper left."""
    from scipy.ndimage import distance_transform_edt
    rng = np.random.default_rng(3)

    def pebbles(cell: float) -> np.ndarray:
        # rounded domes: distance to the nearest random seed, inverted and softened
        seeds = np.ones((h, w), bool)
        n = int(w * h / cell ** 2)
        seeds[rng.integers(0, h, n), rng.integers(0, w, n)] = False
        d = distance_transform_edt(seeds).astype(np.float32)
        return -np.sqrt(np.minimum(d / cell, 1.0))

    hgt = pebbles(7.0) + 0.5 * pebbles(15.0)
    hgt = gaussian_filter(hgt, 0.9)
    hgt += 0.25 * gaussian_filter(rng.standard_normal((h, w)).astype(np.float32), 0.6)   # fine skin
    hgt += 0.8 * gaussian_filter(rng.standard_normal((h, w)).astype(np.float32), 40)     # gentle waviness
    gy, gx = np.gradient(hgt * 2.2)
    lam = np.clip((-gx * LIGHT[0] - gy * LIGHT[1] + LIGHT[2]) / np.sqrt(1 + gx ** 2 + gy ** 2), 0, 1)
    spec = lam ** 24                                                    # leather sheen on the pebble tops
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    fall = 1.0 + 0.35 * (1 - xx / w) * (1 - yy / h) - 0.2 * (yy / h)
    v = (0.075 + 0.11 * (lam - LIGHT[2]) + 0.10 * spec) * fall
    rgb = np.stack([v * 1.02, v, v * 0.97])                              # a hair warm, like dyed hide
    return to_img(np.clip(rgb, 0, 1), np.ones((h, w), np.float32)).convert("RGB")


RECESS_SCALE = 1.2              # recess image spans 1.2 × gauge diameter, centred
RECESS_OFFSET = [0.02, 0.03]    # × diameter, away from the light


def render_recess(size: int = 600) -> Image.Image:
    """Soft shadow a gauge casts onto the dash (drawn under the gauge, scaled to it)."""
    sh = Image.new("L", (size, size), 0)
    d = size / RECESS_SCALE
    o = (size - d) / 2
    ImageDraw.Draw(sh).ellipse([o, o, o + d, o + d], fill=170)
    sh = sh.filter(ImageFilter.GaussianBlur(d * 0.03))
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.putalpha(sh)
    return out


# Pi/Mac layout at 1280×720: (gauge id, centre x, centre y, display diameter)
LAYOUT = [("tach", 355, 360, 670),
          ("advance", 838, 122, 228), ("vacuum", 1110, 122, 228),
          ("volts", 838, 360, 228), ("coil", 1110, 360, 228),
          ("temp", 838, 598, 228)]
LAMP = (1110, 548, 60)   # x, y, diameter of the status lamp (slot 6)
# status text under the lamp: headline + up to two lines of detail (base coordinates)
STATUS_PANEL = {"cx": 1110, "headline_y": 602, "detail_y": 632, "width": 236,
                "headline_px": 21, "detail_px": 15}

# iPhone and iPad held upright, at 720×1280: tach on top, two rows of three below, the status
# lamp and text in the last cell (as in slot 6 above), CHECK lamp in the lower left corner.
# The Pi never uses it; the fascia is cropped to fill whatever the screen is.
PORTRAIT = {"base": [720, 1280],
            "layout": [("tach", 360, 360, 670),
                       ("advance", 125, 840, 220), ("vacuum", 360, 840, 220), ("volts", 595, 840, 220),
                       ("coil", 125, 1080, 220), ("temp", 360, 1080, 220)],
            "lamp": (595, 1030, 60),
            "check_lamp": (46, 1234, 56),
            "status_panel": {"cx": 595, "headline_y": 1084, "detail_y": 1114, "width": 220,
                             "headline_px": 21, "detail_px": 15}}


def layout_manifest(manifest: dict) -> None:
    """Writes the layout entries only, so `--layout` changes placement without re-encoding artwork."""
    manifest["base"] = [1280, 720]               # layout coordinates are authored at this size
    manifest["layout"] = [dict(zip(("id", "cx", "cy", "diameter"), l)) for l in LAYOUT]
    manifest["lamp"]["place"] = dict(zip(("cx", "cy", "diameter"), LAMP))
    manifest["status_panel"] = STATUS_PANEL
    p = PORTRAIT
    manifest["portrait"] = {"base": p["base"],
                            "layout": [dict(zip(("id", "cx", "cy", "diameter"), l)) for l in p["layout"]],
                            "lamp": dict(zip(("cx", "cy", "diameter"), p["lamp"])),
                            "check_lamp": dict(zip(("cx", "cy", "diameter"), p["check_lamp"])),
                            "status_panel": p["status_panel"]}


def mock(values: dict[str, float | None], lamp_on: bool, night: bool = False) -> Image.Image:
    """Full 1280×720 dashboard preview, composited like the apps do it."""
    fascia = Image.open(OUT / ("fascia_night.jpg" if night else "fascia.jpg")).resize((1280, 720), Image.LANCZOS).convert("RGBA")
    specs = {g.id: g for g in GAUGES}
    for gid, cx, cy, dia in LAYOUT:
        g = specs[gid]
        im = composite(g, OUT / gid, values[gid], background=None, night=night).resize((dia, dia), Image.LANCZOS)
        rs = round(dia * RECESS_SCALE)
        recess = Image.open(OUT / "recess.png").resize((rs, rs), Image.LANCZOS)
        fascia.alpha_composite(recess, (cx - rs // 2 + round(dia * RECESS_OFFSET[0]),
                                        cy - rs // 2 + round(dia * RECESS_OFFSET[1])))
        fascia.alpha_composite(im, (cx - dia // 2, cy - dia // 2))
    lx, ly, ld = LAMP
    lamp = Image.open(OUT / ("lamp_red.png" if lamp_on else "lamp_off.png")).resize((ld, ld), Image.LANCZOS)
    fascia.alpha_composite(lamp, (lx - ld // 2, ly - ld // 2))
    return fascia.convert("RGB")


def main(argv):
    preview = "--preview" in argv
    OUT.mkdir(parents=True, exist_ok=True)
    PREVIEWS.mkdir(parents=True, exist_ok=True)
    only = [a for a in argv if not a.startswith("--")]
    manifest_path = OUT / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {"gauges": {}}
    if "--layout" in argv:
        layout_manifest(manifest)
        manifest_path.write_text(json.dumps(manifest, indent=1) + "\n")
        return print("layout written")
    for g in GAUGES:
        if not only or g.id in only:
            manifest["gauges"][g.id] = render(g, preview)
    # In the big slot every gauge uses the tach's LCD layout (Eric, 2026-11-29), so each small
    # gauge gets a second face with the standard window, in <id>_big/ and "gauges_big".
    big = manifest.setdefault("gauges_big", {})
    for g in GAUGES:
        if g.lcd_box != (LCD_CY, LCD_W, LCD_H) and (not only or g.id in only):
            big[g.id] = render(replace(g, id=g.id + "_big", lcd_box=(LCD_CY, LCD_W, LCD_H)), False)
    for old in ("lamp_on.png",):
        (OUT / old).unlink(missing_ok=True)
    lamps = render_lamp()
    for name, im in lamps.items():
        im.save(OUT / f"lamp_{name}.png", optimize=True)
    fascia = render_fascia()
    fascia.save(OUT / "fascia.jpg", quality=90)
    Image.eval(fascia, lambda v: int(v * 0.30)).save(OUT / "fascia_night.jpg", quality=90)
    manifest["fascia_night"] = "fascia_night.jpg"
    render_recess().save(OUT / "recess.png", optimize=True)
    manifest["recess"] = {"file": "recess.png", "scale": RECESS_SCALE, "offset": RECESS_OFFSET}
    manifest["lamp"] = {"states": {k: f"lamp_{k}.png" for k in lamps},
                        "place": dict(zip(("cx", "cy", "diameter"), LAMP))}
    save_check_lamp(manifest)
    manifest["palette"] = {k: [{"id": i, "name": nm, "rgb": list(c)} for i, nm, c in v] for k, v in PALETTE.items()}
    manifest["palette"] |= {"default": {"dial": "black", "ink": "cream"}, "night_tint": list(NIGHT_TINT),
                            "min_contrast": MIN_CONTRAST, "dial_shade": DIAL_SHADE}
    manifest["fascia"] = "fascia.jpg"
    layout_manifest(manifest)
    manifest.pop("layout_1280x720", None)
    manifest["light"] = [round(float(v), 4) for v in LIGHT]
    manifest["fonts"] = {"lcd": {"file": "../fonts/" + FONT_LCD.name, "family": "DSEG7 Classic",
                                 "postscript": "DSEG7Classic-Bold"},
                         "status": {"file": "../fonts/" + FONT_TXT.name, "family": "Barlow Semi Condensed",
                                    "postscript": "BarlowSemiCondensed-Medium"}}
    manifest_path.write_text(json.dumps(manifest, indent=1) + "\n")
    if preview:
        mock({"tach": 3200, "advance": 29.2, "vacuum": 13.7, "volts": 14.1, "coil": 2.9, "temp": 62},
             lamp_on=False).save(PREVIEWS / "preview_dashboard.png")
        mock({k: None for k in ("tach", "advance", "vacuum", "volts", "coil", "temp")},
             lamp_on=True).save(PREVIEWS / "preview_dashboard_nodata.png")
        mock({"tach": 3200, "advance": 29.2, "vacuum": 13.7, "volts": 14.1, "coil": 2.9, "temp": 62},
             lamp_on=False, night=True).save(PREVIEWS / "preview_dashboard_night.png")
    print("rendered:", ", ".join(g.id for g in GAUGES if not only or g.id in only))


if __name__ == "__main__":
    main(sys.argv[1:])
