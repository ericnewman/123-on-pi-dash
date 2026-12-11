"""Gauge face colors: which dial and number colors may go together. Mirrors `GaugePalette.swift`;
the palette itself is in assets/gauges/manifest.json ("palette"), written by render.py.

A pair is offered only when the numbers stand out from the dial: the WCAG contrast ratio between
them, with the dial at its average shading, must reach `min_contrast`. That also rules out a dial
and numbers of the same color.
"""

from __future__ import annotations


def _lum(rgb) -> float:
    def ch(c):
        c = c / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b) -> float:
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _rgb(palette: dict, kind: str, id: str):
    return next((c["rgb"] for c in palette[kind] if c["id"] == id), None)


def allowed(palette: dict, dial: str, ink: str) -> bool:
    d, i = _rgb(palette, "dial", dial), _rgb(palette, "ink", ink)
    if d is None or i is None:
        return False
    shaded = [c * palette["dial_shade"] for c in d]
    return contrast(shaded, i) >= palette["min_contrast"]
