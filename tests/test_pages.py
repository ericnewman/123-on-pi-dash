"""The models behind the Pi's Curves, Drive Logs and Settings screens."""

import json
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication  # noqa: E402

from dash.pages import CurvesModel, DriveRecorder, LogsModel, Settings, _decimate  # noqa: E402
from tune123.curve import DEFAULT  # noqa: E402
from tune123.protocol import FrameId, encode_value  # noqa: E402
from tune123.telemetry import Telemetry  # noqa: E402
from tune123.timing import EngineDatabase  # noqa: E402

DB = EngineDatabase.load(Path(__file__).resolve().parent.parent / "assets" / "engines.json")
APP = QCoreApplication.instance() or QCoreApplication([])


def frame(fid, v) -> bytes:
    return encode_value(fid, v).encode()


def test_settings_persist_and_reject_unknown_engines(tmp_path):
    s = Settings(DB, tmp_path / "settings.json")
    assert s.engineId == "MG MGB *" and s.nightMode == "auto" and s.record
    s.setEngine("MG MGB 18V 846/847")
    s.setEngine("no such engine")
    s.setNightMode("night")
    s.setRecord(False)
    again = Settings(DB, tmp_path / "settings.json")
    assert (again.engineId, again.nightMode, again.record) == ("MG MGB 18V 846/847", "night", False)


def test_recorder_writes_only_live_frames_while_recording_is_on(tmp_path):
    s = Settings(DB, tmp_path / "settings.json")
    live = {"on": False}
    rec = DriveRecorder(s, lambda: live["on"], folder=tmp_path / "logs", clock=iter(range(100)).__next__)
    rec.write(frame(FrameId.RPM, 900))          # not live: dropped
    live["on"] = True
    rec.write(frame(FrameId.RPM, 1000))
    s.setRecord(False)
    rec.write(frame(FrameId.RPM, 1100))         # recording off: dropped
    rec.close()
    (log,) = (tmp_path / "logs").glob("drive-*.log")
    lines = [ln for ln in log.read_text().splitlines() if not ln.startswith("#")]
    assert len(lines) == 1

    m = LogsModel(tmp_path / "logs").open(log.name)
    assert m["frames"] == 1 and m["charts"][0]["title"] == "RPM" and m["charts"][0]["points"][0][1] == 1000
    assert "error" in LogsModel(tmp_path / "logs").open("../../etc/passwd")   # names only
    (tmp_path / "logs" / "bluetooth.log").write_text("INFO:not a drive\n")
    assert [x["name"] for x in LogsModel(tmp_path / "logs").logs] == [log.name]  # the Bluetooth log isn't a drive


def test_decimate_keeps_spikes():
    s = [[t, 0.0] for t in range(1000)]
    s[500][1] = 99.0
    d = _decimate(s, 100)
    assert len(d) <= 102 and max(p[1] for p in d) == 99.0


def test_curves_model_judges_the_live_reading(tmp_path):
    tel = Telemetry(clock=lambda: 0.0)
    s = Settings(DB, tmp_path / "settings.json")
    s.setEngine("MG MGB 18V 846/847")
    m = CurvesModel(tel, lambda: False, s, DEFAULT, "Default curve", checked=True, note="")
    m.active = True
    for fid, v in ((FrameId.RPM, 3000), (FrameId.ADVANCE, 28), (FrameId.MAP, 100)):
        tel.feed(frame(fid, v))
    m.run()
    live = m.live
    assert live["onCurve"] == 28 and live["difference"] == 0
    assert live["flags"][0]["message"].startswith("Check the loaded curve: 28.0° at 3000 rpm")
    assert live["trail"][-1][2] is True              # 28° is outside the 846/847's 7–20° at 3000
    assert m.plot["band"] and m.plot["published"]


def test_curve_picker_lists_and_uses_only_files_in_the_curves_folder(tmp_path):
    folder = tmp_path / "123 Curves"
    folder.mkdir()
    src = Path(__file__).resolve().parent.parent / "testdata" / "test_curve.123"
    (folder / "Mine.123").write_bytes(src.read_bytes())
    (folder / "MG").mkdir()
    (folder / "MG" / "MG-4 9.123").write_bytes(src.read_bytes())
    s = Settings(DB, tmp_path / "settings.json")
    used = []
    m = CurvesModel(Telemetry(clock=lambda: 0.0), lambda: True, s, DEFAULT, "Default curve", checked=False, note="",
                    simulated=True, on_curve=used.append, folder=folder)
    assert [(c["name"], c["group"]) for c in m.curveList] == [
        ("Default curve", "My curves"), ("Mine", "My curves"), ("test", "MG")]   # a maker's curve shows its file's own title
    assert m.curveGroups == ["My curves", "MG"]
    assert m.useCurve(m.curveList[2]["id"])            # a maker's folder is allowed
    mine = m.curveList[1]["id"]
    assert m.preview(mine)["vacuumStart"] == 1500
    assert not m.useCurve(str(src))                     # outside the folder
    assert m.useCurve(mine) and used and m.plot["curveName"] == "Mine"
    assert Settings(DB, tmp_path / "settings.json")._v["curve"] == mine    # remembered


def test_gauge_face_colors_persist_and_refuse_clashing_pairs(tmp_path):
    pal = json.loads((Path(__file__).resolve().parent.parent / "assets" / "gauges" / "manifest.json").read_text())["palette"]
    s = Settings(DB, tmp_path / "settings.json", palette=pal)
    assert s.faces["dial"] == "black" and s.faces["ink"] == "cream" and not s.faces["custom"]
    s.setDial("ivory")                      # cream on ivory doesn't stand out: refused
    assert s.faces["dial"] == "black"
    s.setInk("black"); assert s.faces["ink"] == "cream"     # black on black: refused
    s.setInk("amber"); s.setDial("navy")
    again = Settings(DB, tmp_path / "settings.json", palette=pal)
    assert (again.faces["dial"], again.faces["ink"], again.faces["custom"]) == ("navy", "amber", True)
    assert [c["ok"] for c in again.faces["inks"] if c["id"] == "black"] == [False]


def test_curves_load_in_the_background_with_progress(tmp_path):
    import time
    folder = tmp_path / "123 Curves"
    (folder / "MG").mkdir(parents=True)
    src = (Path(__file__).resolve().parent.parent / "testdata" / "test_curve.123").read_bytes()
    for i in range(20):
        (folder / "MG" / f"c{i:02}.123").write_bytes(src)
    m = CurvesModel(Telemetry(clock=lambda: 0.0), lambda: True, Settings(DB, tmp_path / "s.json"), DEFAULT,
                    "Default curve", checked=False, note="", folder=folder)
    seen = []
    m.loadingChanged.connect(lambda: seen.append((m.loading, m.loadDone, m.loadTotal)))
    m.refreshCurves()
    assert m.loading and m.loadTotal == 20
    end = time.time() + 5
    while m.loading and time.time() < end:
        APP.processEvents()
        time.sleep(0.01)
    assert not m.loading and len(m.curveList) == 21          # the default plus the 20 files
    assert any(done > 0 for _, done, _ in seen)               # progress was reported on the way
    m.refreshCurves()
    assert not m.loading                                      # nothing changed: not read again
    (folder / "MG" / "new.123").write_bytes(src)
    m.refreshCurves()
    assert m.loading                                          # a new file: read again


def test_check_lamp_matches_vectors():
    from conftest import VECTORS
    from dash.pages import Warnings
    from tune123.timing import TimingFlag
    w = Warnings()
    for step in VECTORS["check_lamp"]["steps"]:
        if step.get("ack"):
            w.acknowledge()
        elif step.get("clear"):
            w.clear()
        elif step.get("clear_earlier"):
            w.clearEarlier()
        else:
            w.feed([TimingFlag(k, f"{k} message", "basis") for k in step["flags"]], now=step["t"])
        assert w.lit == step["lit"], step
        assert [[e["kind"], e["now"], e["count"]] for e in w.ordered()] == step["items"], step
    w.feed([TimingFlag("chargingLow", "12.4 V", "owners")], now=0)
    assert w.items[0]["title"] == "Charging low" and w.items[0]["remedy"] and w.items[0]["first"]


def test_every_flag_kind_has_a_remedy():
    from tune123.timing import _CHECKS, KINDS, REMEDY
    assert list(REMEDY) == list(KINDS) == _CHECKS["order"] and all(t and r for t, r in REMEDY.values())


def test_curve_library_matches_vectors():
    from conftest import VECTORS
    lib = (Path(__file__).resolve().parent.parent / "testdata" / "curve_library").resolve()
    m = CurvesModel(Telemetry(clock=lambda: 0.0), lambda: True, Settings(DB, Path("/nonexistent/s.json")), DEFAULT,
                    "Default curve", checked=False, note="", folder=lib)
    rows = [[c["group"], c["name"], c["detail"], c.get("notes", ""),
             c["id"] if c["id"] == "default" else str(Path(c["id"]).relative_to(lib))] for c in m.curveList]
    assert rows == VECTORS["curve_library"]["rows"]
