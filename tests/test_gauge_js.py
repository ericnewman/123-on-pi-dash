"""Runs dash/qml/gauge.js in Qt's own JS engine against the renderer's samples, so the
Pi's needle angles and LCD text match the artwork exactly."""

import json
from pathlib import Path

import pytest

QtQml = pytest.importorskip("PySide6.QtQml")
from PySide6.QtCore import QCoreApplication  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = json.loads((ROOT / "assets/gauges/manifest.json").read_text())
JS = (ROOT / "dash/qml/gauge.js").read_text().replace(".pragma library", "")


@pytest.fixture(scope="module")
def js():
    app = QCoreApplication.instance() or QCoreApplication([])  # noqa: F841
    eng = QtQml.QJSEngine()
    r = eng.evaluate(JS)
    assert not r.isError(), r.toString()
    return eng


def call(eng, fn, gauge, arg, key=None):
    m = json.dumps(MANIFEST["gauges"][gauge][key] if key else MANIFEST["gauges"][gauge])
    r = eng.evaluate(f"{fn}({m}, {json.dumps(arg)})")
    assert not r.isError(), r.toString()
    return r.toVariant()


@pytest.mark.parametrize("gauge", MANIFEST["gauges"])
def test_lcd_text_matches_renderer(js, gauge):
    for v, want in MANIFEST["gauges"][gauge]["lcd_samples"]:
        assert call(js, "lcdText", gauge, v, "lcd") == want, (gauge, v)


@pytest.mark.parametrize("gauge", MANIFEST["gauges"])
def test_angle_matches_renderer(js, gauge):
    for v, want in MANIFEST["gauges"][gauge]["angle_samples"]:
        assert call(js, "angle", gauge, v) == pytest.approx(want), (gauge, v)
