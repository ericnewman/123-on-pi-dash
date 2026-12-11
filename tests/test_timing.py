"""Timing checks and assessment against the shared cases in vectors.json ("timing"),
which apple/Tune123Kit/Tests/SharedTimingTests.swift also runs."""

import json
from pathlib import Path

import pytest

from conftest import VECTORS
from tune123.calibration import BaroCapture, Calibration
from tune123.curve import DEFAULT
from tune123.drive import summarize
from tune123.timing import EngineDatabase, EngineProfile, TimingChecker, TimingReading

V = VECTORS["timing"]
DB = EngineDatabase.load(Path(__file__).resolve().parent.parent / "assets" / "engines.json")


def engine(case):
    if c := case.get("custom"):
        return EngineProfile.custom(c["name"], [tuple(p) for p in c["points"]])
    return DB.profile(case["engine"]) if case.get("engine") else None


def checker(case):
    return TimingChecker(engine(case), DEFAULT if case.get("curve") == "default" else None,
                         Calibration(**case.get("calibration", {})))


def test_database_groups_engines_by_car_with_any_first():
    mgb = dict(DB.cars)["MG MGB"]
    assert mgb[0].id == "MG MGB *" and len(mgb) > 5 and len(DB.cars) > 10
    ids = [p.id for p in DB.profiles]
    assert len(set(ids)) == len(ids)


@pytest.mark.parametrize("v", V["bands"], ids=lambda v: f"{v['engine']}@{v['rpm']}")
def test_band(v):
    b = engine(v).band(v["rpm"])
    assert (list(b) if b else None) == v["band"]


@pytest.mark.parametrize("v", V["band_contains"])
def test_band_contains(v):
    lo, hi = engine(v).band(v["rpm"])
    assert all(lo <= x <= hi for x in v["values"])


@pytest.mark.parametrize("v", V["published_points"])
def test_published_points(v):
    pts = engine(v).published_points
    assert [y for x, y in pts if v["rpm"] is None or x == v["rpm"]] == v["y"]


@pytest.mark.parametrize("v", V["curve_outside"])
def test_curve_outside(v):
    w = checker(v).curve_outside()
    assert (w[:2] if w else (None,)) == ((v["rpm"], v["advance"]) if v["rpm"] is not None else (None,))


@pytest.mark.parametrize("v", V["rpm_only"])
def test_rpm_only_advance(v):
    assert checker(v).rpm_only_advance(TimingReading(**v["reading"])) == v["expect"]


@pytest.mark.parametrize("v", V["out_of_range"])
def test_out_of_range(v):
    assert checker(v).out_of_range(TimingReading(**v["reading"])) is v["expect"]


@pytest.mark.parametrize("v", V["flag_sequences"], ids=lambda v: v["name"])
def test_flag_sequence(v):
    c = checker(v)
    for s in v["steps"]:
        flags = c.update(TimingReading(**s["reading"]), now=s["t"])
        assert [f.kind for f in flags] == s["kinds"], s
        if "messages" in s:
            assert [f.message for f in flags] == s["messages"]


@pytest.mark.parametrize("v", V["assessments"], ids=lambda v: v["name"])
def test_assessment(v):
    readings = [TimingReading(rpm=r, advance=a, map_kpa=m) for r, a, m, n in v["readings"] for _ in range(n)]
    a = checker(v).assess(readings)
    x = v["expect"]
    for rpm, change in x.get("change", []):
        assert next(r for r in a.rows if r.rpm == rpm).change == change
    if "advice_first" in x:
        assert a.advice[0] == x["advice_first"]
    if "advice_count" in x:
        assert len(a.advice) == x["advice_count"]
    for p in x.get("advice_prefixes", []):
        assert any(s.startswith(p) for s in a.advice)
    for n in x.get("notes", []):
        assert n in a.notes
    for p in x.get("note_prefixes", []):
        assert any(s.startswith(p) for s in a.notes)
    if "basis" in x:
        assert a.basis == x["basis"]
    if "used" in x:
        assert (a.used, a.total) == (x["used"], x["total"])


C = VECTORS["calibration"]


@pytest.mark.parametrize("v", C["offsets"])
def test_offset(v):
    assert Calibration.offset(v["measured"], v["reported"]) == v["offset"]


@pytest.mark.parametrize("v", C["baro"], ids=lambda v: v["name"])
def test_baro_capture(v):
    b = BaroCapture()
    assert [b.feed(rpm, kpa, t) for t, rpm, kpa in v["steps"]] == v["captures"]


def test_drive_summary():
    d = VECTORS["drive"]
    recs = [(t, bytes.fromhex(h)) for t, h in d["records"]]
    got, want = summarize(recs, Calibration(**d["calibration"])), d["expect"]
    assert json.loads(json.dumps(got)) == want      # Python wrote the expected values


@pytest.mark.parametrize("v", VECTORS["palette"]["pairs"], ids=lambda v: f'{v["dial"]}-{v["ink"]}')
def test_palette_pairs(v):
    from tune123.palette import allowed
    pal = json.loads((Path(__file__).resolve().parent.parent / "assets" / "gauges" / "manifest.json").read_text())["palette"]
    assert allowed(pal, v["dial"], v["ink"]) is v["allowed"]
    assert not allowed(pal, v["dial"], "no such color")
