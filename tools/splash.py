"""Builds the Pi's boot splash: the Endogen logo, then 123 On Pi, then a still of the gauges at
rest that stays up until the dash draws (Eric, 2026-11-29). Writes landscape PNGs to
assets/brand/splash/ (the dash shows gauges.png under its gauges while they load) and
framebuffer images to deploy/splash/ for deploy/splash.sh.

    QT_QPA_PLATFORM=offscreen .venv/bin/python -m dash.app --source replay --file /dev/null \\
        --once --size 1280x720 --screenshot /tmp/rest.png --after 4
    .venv/bin/python tools/splash.py /tmp/rest.png

The Pi's framebuffer is the portrait panel: 720×1280, RGB565, and the dash turns the stage 90°
clockwise, so each image is turned the same way. Needs pillow and numpy.
"""

import gzip
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
BRAND, FONTS = ROOT / "assets/brand", ROOT / "assets/fonts"
OUT_PNG, OUT_FB = BRAND / "splash", ROOT / "deploy/splash"
W, H = 1280, 720
NIGHT, FROST, MIST = (13, 17, 23), (232, 237, 242), (139, 150, 163)   # Endogen brand tokens


def font(px: int, weight: int) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(FONTS / "SpaceGrotesk[wght].ttf"), px)
    f.set_variation_by_axes([weight])
    return f


def fit(im: Image.Image, w: int) -> Image.Image:
    return im.resize((w, round(im.height * w / im.width)), Image.LANCZOS)


def endogen() -> Image.Image:
    """The large Endogen lockup alone, centered (Eric: no app name on the first card)."""
    im = Image.new("RGBA", (W, H), NIGHT + (255,))
    lock = fit(Image.open(BRAND / "endogen-lockup-dark-1200.png").convert("RGBA"), 760)
    im.alpha_composite(lock, (W // 2 - lock.width // 2, H // 2 - lock.height // 2))
    return im


def app() -> Image.Image:
    """The app leads, "by" and the Endogen lockup below (brand rule 8)."""
    im = Image.new("RGBA", (W, H), NIGHT + (255,))
    d = ImageDraw.Draw(im)
    icon = fit(Image.open(BRAND / "app-icon.png").convert("RGBA"), 220)
    im.alpha_composite(icon, (W // 2 - icon.width // 2, 150))
    d.text((W // 2, 430), "123 On Pi", font=font(92, 700), fill=FROST, anchor="mm")
    by, lock = font(30, 400), fit(Image.open(BRAND / "endogen-lockup-dark-1200.png").convert("RGBA"), 180)
    bw = d.textlength("by", font=by)
    x0 = W / 2 - (bw + 14 + lock.width) / 2
    d.text((x0, 545), "by", font=by, fill=MIST, anchor="lm")
    im.alpha_composite(lock, (round(x0 + bw + 14), 545 - lock.height // 2))
    return im


def gauges(screenshot: Path) -> Image.Image:
    """The dash at rest, with the replay's STOPPED status painted out: the leather and an unlit lamp."""
    m = json.loads((ROOT / "assets/gauges/manifest.json").read_text())
    im = Image.open(screenshot).convert("RGBA").resize((W, H))
    fascia = Image.open(ROOT / "assets/gauges" / m["fascia"]).convert("RGBA")
    fascia = fascia.resize((W, round(fascia.height * W / fascia.width))).crop((0, 0, W, H))
    box = (1030, 515, 1190, 665)                       # the lamp and status text, in 1280×720
    im.paste(fascia.crop(box), box[:2])
    p = m["lamp"]["place"]
    lamp = Image.open(ROOT / "assets/gauges" / m["lamp"]["states"]["off"]).convert("RGBA").resize((p["diameter"],) * 2)
    im.alpha_composite(lamp, (p["cx"] - p["diameter"] // 2, p["cy"] - p["diameter"] // 2))
    return im


def framebuffer(im: Image.Image) -> bytes:
    """Turned 90° clockwise onto the portrait panel, as RGB565 little-endian."""
    a = np.asarray(im.convert("RGB").transpose(Image.Transpose.ROTATE_270), np.uint16)
    rgb565 = ((a[..., 0] >> 3) << 11) | ((a[..., 1] >> 2) << 5) | (a[..., 2] >> 3)
    return rgb565.astype("<u2").tobytes()


def main(argv: list[str]) -> None:
    OUT_PNG.mkdir(parents=True, exist_ok=True)
    OUT_FB.mkdir(parents=True, exist_ok=True)
    for name, im in (("endogen", endogen()), ("app", app()), ("gauges", gauges(Path(argv[0])))):
        im.convert("RGB").save(OUT_PNG / f"{name}.png", optimize=True)
        (OUT_FB / f"{name}.rgb565.gz").write_bytes(gzip.compress(framebuffer(im), 9))
        print("wrote", name)


if __name__ == "__main__":
    main(sys.argv[1:])
