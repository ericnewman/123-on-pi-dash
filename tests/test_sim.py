import io

import pytest

from conftest import VECTORS
from tune123.curve import DEFAULT, Curve
from tune123.protocol import FrameId
from tune123.sources.replay import FrameLogger, read_log
from tune123.sources.sim import Engine, SimSource
from tune123.telemetry import Telemetry


def run(seconds: float, src: SimSource | None = None) -> Telemetry:
    src = src or SimSource()
    tel = Telemetry()
    for payload in src.frames(int(seconds / src.interval)):
        tel.feed(payload)
    return tel


def test_sim_frames_all_decode_cleanly():
    tel = run(30)
    assert tel.frames_bad == 0
    assert set(tel.values) >= {"rpm", "advance_deg", "map_kpa", "temp_c", "current_a", "voltage_v"}


def test_engine_reaches_idle_after_start():
    tel = run(8)     # 2 s off + 1.2 s crank + ~5 s idle
    assert 700 <= tel.values["rpm"] <= 1150
    assert tel.vacuum_inhg > 15     # strong idle vacuum
    assert tel.values["voltage_v"] > 13.5


def test_advance_follows_curve_within_wire_resolution():
    e = Engine(seed=1)
    for _ in range(int(20 / 0.02)):
        e.step(0.02)
    r = e.readings()
    assert r[FrameId.ADVANCE] == pytest.approx(DEFAULT.advance_at(r[FrameId.RPM], r[FrameId.MAP]))


@pytest.mark.parametrize("v", VECTORS["default_curve"])
def test_default_curve(v):
    assert DEFAULT.advance_at(v["rpm"], v["map_kpa"]) == pytest.approx(v["advance"])


def test_load_123_xml_curve(testdata):
    fc = VECTORS["file_curve"]
    c = Curve.load(testdata / fc["file"])
    assert list(c.advance[0]) == fc["first_advance_point"]
    assert c.vacuum_start_rpm == fc["vacuum_start_rpm"]
    for v in fc["cases"]:
        assert c.advance_at(v["rpm"], v["map_kpa"]) == pytest.approx(v["advance"])


def test_log_roundtrip(tmp_path):
    buf, clock = io.StringIO(), iter(x * 0.02 for x in range(10_000)).__next__
    log = FrameLogger(buf, clock=clock)
    frames = SimSource().frames(50)
    for f in frames:
        log.write(f)
    p = tmp_path / "drive.log"
    p.write_text(buf.getvalue())
    recs = read_log(p)
    assert [b for _, b in recs] == frames
    assert recs[-1][0] == pytest.approx(49 * 0.02)


@pytest.mark.parametrize("faults", [False, True])
def test_demo_faults_trip_the_live_checks(faults):
    """About → DEMO lights the CHECK lamp with each scripted fault in turn; the plain sim never does."""
    from tune123.sources.sim import FAULTS, INTRO_S, LAP_S
    from tune123.timing import TimingChecker, TimingReading
    e, c, seen, dt = Engine(seed=3, faults=faults), TimingChecker(), set(), 0.02
    for i in range(int((INTRO_S + LAP_S * len(FAULTS)) / dt)):
        e.step(dt)
        if i % 12 == 0:                     # about four times a second, as CurvesModel.run
            v = e.readings()
            r = TimingReading(v[FrameId.RPM], v[FrameId.ADVANCE], v[FrameId.MAP], v[FrameId.VOLTAGE],
                              v[FrameId.TEMPERATURE], v[FrameId.TUNING])
            seen |= {f.kind for f in c.update(r, e.t)}
    assert seen == ({k for k in FAULTS if k} if faults else set())
