"""Models behind the Pi's menu screens: Curves, Drive Logs and Settings, plus drive recording.

Telemetry stays the only source of readings; these models only look at it. The Curves model
runs the timing checks four times a second whatever screen is showing, because the assessment
needs the last five minutes of readings.
"""

from __future__ import annotations

import json
import logging
import threading
import xml.etree.ElementTree as ET
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from tune123.calibration import BaroCapture, Calibration
from tune123.curve import Curve, _interp
from tune123.drive import summarize
from tune123.palette import allowed
from tune123.protocol import FrameError, decode, parse, split
from tune123.sources.replay import FrameLogger, read_log
from tune123.telemetry import BARO_KPA, KPA_PER_INHG, Telemetry
from tune123.timing import KINDS, REMEDY, EngineDatabase, TimingChecker, TimingReading, basis

log = logging.getLogger(__name__)

CONFIG = Path.home() / ".config" / "123dash"
LOGS = Path.home() / "123 Logs"
CURVES = Path.home() / "123 Curves"      # .123 files exported from the 123\TUNE+ app
DEFAULT_ID = "default"


def curve_note(simulated: bool, from_file: bool) -> str:
    """Says what the plotted curve is, so it can't be mistaken for one read from the unit."""
    if simulated:
        return "The simulated engine is running on this curve"
    return ("Loaded from a file. The unit's stored curve isn't read over the link." if from_file
            else "Simulation only, not your tune. Choose your .123 file to compare with the unit.")
HISTORY_S = 300.0               # readings kept for the assessment
TRAIL = 40                      # last ten seconds of readings at four a second
RPM_TOP, MAP_TOP = 7000.0, 120.0


def _backlight() -> Path | None:
    return next(Path("/sys/class/backlight").glob("*/brightness"), None)


class Settings(QObject):
    """Choices made on the Settings screen, kept in ~/.config/123dash/settings.json."""

    changed = Signal()

    def __init__(self, db: EngineDatabase, path: Path = CONFIG / "settings.json", state_file: Path | None = None,
                 on_shutdown=None, palette: dict | None = None):
        super().__init__()
        self._db, self._path, self._state_file, self._on_shutdown = db, path, state_file, on_shutdown
        self._pal = palette
        try:
            self._v = json.loads(path.read_text())
        except (OSError, ValueError):
            self._v = {}
        self._v.setdefault("engine", "MG MGB *")
        self._v.setdefault("night", "auto")
        self._v.setdefault("record", True)
        if palette:
            d = palette["default"]
            if not allowed(palette, self._v.get("dial", ""), self._v.get("ink", "")):
                self._v["dial"], self._v["ink"] = d["dial"], d["ink"]
        c = self._v.get("calibration", {})
        self.cal = Calibration(**{k: float(c[k]) for k in ("strobe_offset_deg", "volts_offset", "baro_kpa") if k in c})
        self.cal.ported_vacuum = bool(c.get("ported_vacuum", False))
        self._baro_when = c.get("baro_when", "")
        if self._db.profile(self._v["engine"]) is None:
            self._v["engine"] = self._db.profiles[0].id
        self._bl = _backlight()

    def _save(self):
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(json.dumps(self._v, indent=1))
        except OSError as e:
            log.warning("could not save settings: %s", e)
        self.changed.emit()

    # engine ------------------------------------------------------------------------------
    @property
    def engine(self):
        return self._db.profile(self._v["engine"])

    def _engine_id(self):
        return self._v["engine"]

    def _engine_name(self):
        return self.engine.name

    @Slot(str)
    def setEngine(self, id: str):
        if self._db.profile(id) and id != self._v["engine"]:
            self._v["engine"] = id
            self._save()

    def _engines(self):
        return [{"id": p.id, "name": p.name, "car": car} for car, ps in self._db.cars for p in ps]

    # calibration ----------------------------------------------------------------------------
    def _save_cal(self):
        self._v["calibration"] = {"strobe_offset_deg": self.cal.strobe_offset_deg, "volts_offset": self.cal.volts_offset,
                                  "baro_kpa": self.cal.baro_kpa, "baro_when": self._baro_when,
                                  "ported_vacuum": self.cal.ported_vacuum}
        self._save()

    @Slot(float, float)
    def calibrateTiming(self, measured: float, reported: float):
        """`measured`: what the timing light reads at the crank; `reported`: the unit's advance then."""
        self.cal.strobe_offset_deg = Calibration.offset(measured, reported)
        self._save_cal()

    @Slot(float, float)
    def calibrateVolts(self, measured: float, reported: float):
        self.cal.volts_offset = Calibration.offset(measured, reported)
        self._save_cal()

    @Slot()
    def resetTiming(self):
        self.cal.strobe_offset_deg = 0.0
        self._save_cal()

    @Slot()
    def resetVolts(self):
        self.cal.volts_offset = 0.0
        self._save_cal()

    def set_baro(self, kpa: float):
        """Called when the engine-stopped pressure is captured, or from Measure now."""
        self.cal.baro_kpa = round(kpa, 1)
        self._baro_when = datetime.now().strftime("%b %-d, %H:%M")
        self._save_cal()

    @Slot()
    def resetBaro(self):
        from tune123.telemetry import BARO_KPA
        self.cal.baro_kpa, self._baro_when = BARO_KPA, ""
        self._save_cal()

    @Slot(bool)
    def setPortedVacuum(self, on: bool):
        self.cal.ported_vacuum = on
        self._save_cal()

    def _cal_v(self):
        return {"strobe": self.cal.strobe_offset_deg, "volts": self.cal.volts_offset,
                "baro": self.cal.baro_kpa, "baroWhen": self._baro_when, "ported": self.cal.ported_vacuum}

    # gauge faces ----------------------------------------------------------------------------
    def _faces(self):
        """The palette with what's chosen, and which colors go with the other choice."""
        if not self._pal:
            return {}
        dial, ink = self._v["dial"], self._v["ink"]
        rgb = lambda c: "#%02x%02x%02x" % tuple(c["rgb"])
        return {"dial": dial, "ink": ink, "custom": (dial, ink) != (self._pal["default"]["dial"], self._pal["default"]["ink"]),
                "dials": [{"id": c["id"], "name": c["name"], "color": rgb(c), "ok": allowed(self._pal, c["id"], ink)}
                          for c in self._pal["dial"]],
                "inks": [{"id": c["id"], "name": c["name"], "color": rgb(c), "ok": allowed(self._pal, dial, c["id"])}
                         for c in self._pal["ink"]],
                "dialColor": next(rgb(c) for c in self._pal["dial"] if c["id"] == dial),
                "inkColor": next(rgb(c) for c in self._pal["ink"] if c["id"] == ink),
                "nightTint": self._pal["night_tint"]}

    @Slot(str)
    def setDial(self, id: str):
        if self._pal and allowed(self._pal, id, self._v["ink"]):
            self._v["dial"] = id
            self._save()

    @Slot(str)
    def setInk(self, id: str):
        if self._pal and allowed(self._pal, self._v["dial"], id):
            self._v["ink"] = id
            self._save()

    @Slot()
    def resetFaces(self):
        if self._pal:
            self._v["dial"], self._v["ink"] = self._pal["default"]["dial"], self._pal["default"]["ink"]
            self._save()

    # night, recording ---------------------------------------------------------------------
    def _night(self):
        return self._v["night"]

    @Slot(str)
    def setNightMode(self, mode: str):
        if mode in ("auto", "day", "night") and mode != self._v["night"]:
            self._v["night"] = mode
            self._save()

    def _gauge_order(self):
        return self._v.get("gauge_order", [])

    @Slot("QVariantList")
    def setGaugeOrder(self, ids):
        """Which gauge sits in each layout slot, in layout order (the first is the big one).
        Set by tapping a small gauge, which trades places with the big one."""
        ids = [str(i) for i in ids]
        if len(set(ids)) == len(ids) and ids != self._gauge_order():
            self._v["gauge_order"] = ids
            self._save()

    def _record(self):
        return bool(self._v["record"])

    @Slot(bool)
    def setRecord(self, on: bool):
        if on != self._v["record"]:
            self._v["record"] = on
            self._save()

    # brightness ---------------------------------------------------------------------------
    def _has_backlight(self):
        return self._bl is not None

    def _brightness(self):
        """0–1, or 1 with no backlight control (an HDMI screen)."""
        try:
            top = float((self._bl.parent / "max_brightness").read_text())
            return float(self._bl.read_text()) / top
        except (AttributeError, OSError, ValueError, ZeroDivisionError):
            return 1.0

    @Slot(float)
    def setBrightness(self, f: float):
        if self._bl is None:
            return
        try:
            top = int((self._bl.parent / "max_brightness").read_text())
            # never fully dark: a black screen looks like a dead Pi
            self._bl.write_text(str(max(round(top * 0.08), round(top * min(1.0, f)))))
        except (OSError, ValueError) as e:
            log.warning("could not set brightness: %s", e)
        self.changed.emit()

    # Bluetooth unit, power ----------------------------------------------------------------
    def _unit(self):
        try:
            return json.loads(self._state_file.read_text()).get("address") or ""
        except (AttributeError, OSError, ValueError):
            return ""

    @Slot()
    def forgetUnit(self):
        """The next search connects to whichever 123\\TUNE+ answers first."""
        if self._state_file:
            self._state_file.unlink(missing_ok=True)
        self.changed.emit()
        self.unitForgotten.emit()

    unitForgotten = Signal()

    # capture of the unit's curve replies ---------------------------------------------------
    captureChanged = Signal()

    def set_capture_handler(self, start):
        """`start()` reconnects with the capture on; None when the source isn't the live unit."""
        self._capture_start = start
        self.captureChanged.emit()

    def capture_done(self, path, note: str):
        self._capture_note = (f"Saved to {str(path).replace(str(Path.home()), '~')}: {note}." if path else note + ".")
        self.captureChanged.emit()

    @Slot()
    def captureCurve(self):
        if getattr(self, "_capture_start", None):
            self._capture_note = "Reconnecting to read the curve data… keep the ignition on."
            self.captureChanged.emit()
            self._capture_start()

    captureAvailable = Property(bool, lambda s: getattr(s, "_capture_start", None) is not None, notify=captureChanged)
    captureNote = Property(str, lambda s: getattr(s, "_capture_note", ""), notify=captureChanged)

    @Slot()
    def shutDown(self):
        if self._on_shutdown:
            self._on_shutdown()

    engineId = Property(str, _engine_id, notify=changed)
    engineName = Property(str, _engine_name, notify=changed)
    engines = Property("QVariantList", _engines, constant=True)
    nightMode = Property(str, _night, notify=changed)
    gaugeOrder = Property("QVariantList", _gauge_order, notify=changed)
    record = Property(bool, _record, notify=changed)
    hasBacklight = Property(bool, _has_backlight, constant=True)
    brightness = Property(float, _brightness, notify=changed)
    unit = Property(str, _unit, notify=changed)
    calibration = Property("QVariantMap", _cal_v, notify=changed)
    faces = Property("QVariantMap", _faces, notify=changed)


class CurvesModel(QObject):
    """The plotted curve, the engine's published range, and the live reading against both."""

    plotChanged, liveChanged = Signal(), Signal()

    def __init__(self, tel: Telemetry, is_stale, settings: Settings, curve: Curve, curve_name: str,
                 checked: bool, note: str, live_unit: bool = False, simulated: bool = False,
                 on_curve=None, folder: Path = CURVES, on_flags=None):
        super().__init__()
        self._t, self._is_stale, self._s = tel, is_stale, settings
        self._curve, self._name, self._note = curve, curve_name, note
        # The default curve on a live link is only a picture, so nothing is checked against it.
        self._checker = TimingChecker(settings.engine, curve if checked else None, settings.cal)
        self._baro = BaroCapture()
        self._live_unit = live_unit     # only the real unit calibrates; the simulator doesn't
        self._simulated, self._on_curve, self._dir = simulated, on_curve, folder
        self._on_flags = on_flags or (lambda flags: None)
        self._curves: list[dict] | None = None
        self._sig: list | None = None          # the curve files as last read: path, mtime, size
        self._loading, self._load_done, self._load_total = False, 0, 0
        self._progress.connect(self._on_progress)
        self._loaded.connect(self._on_loaded)
        tel.baro_kpa = settings.cal.baro_kpa
        self._history: list[tuple[float, TimingReading]] = []
        self._live: dict = {}
        self._flags: list[dict] = []
        self._trail: list[list] = []
        self._active = False            # the Curves screen is showing
        settings.changed.connect(self._engine_changed)
        self._timer = QTimer(self, interval=250, timeout=self.run)
        self._timer.start()

    def _engine_changed(self):
        self._t.baro_kpa = self._s.cal.baro_kpa
        if self._checker.engine is not self._s.engine:
            self._checker.engine = self._s.engine
            self._checker._since.clear()
            self.plotChanged.emit()
            self.run()

    def reading(self) -> TimingReading:
        if self._is_stale():
            return TimingReading()
        v = self._t.values
        return TimingReading(v.get("rpm"), v.get("advance_deg"), v.get("map_kpa"), v.get("voltage_v"), v.get("temp_c"),
                             v.get("tuning_raw"))

    def _engine_stopped_pressure(self, now: float):
        """Feeds the air-pressure capture: fresh pressure with the engine stopped."""
        if not self._live_unit or self._t.age("map_kpa") > 1.0:
            return
        rpm = self._t.values.get("rpm") if self._t.age("rpm") <= 1.0 else 0.0
        if (kpa := self._baro.feed(rpm, self._t.values["map_kpa"], now)) is not None:
            self._s.set_baro(kpa)

    @Slot(result=bool)
    def measureBaro(self) -> bool:
        """Measure now, from the Calibrate screen: only with the engine stopped."""
        rpm = self._t.values.get("rpm") if self._t.age("rpm") <= 1.0 else 0.0
        kpa = self._t.values.get("map_kpa")
        if (not self._live_unit or self._t.age("map_kpa") > 1.0 or (rpm or 0) > 0 or kpa is None
                or not 80 <= kpa <= 106):
            return False
        self._s.set_baro(kpa)
        return True

    @Slot()
    def run(self, now: float | None = None):
        now = time.monotonic() if now is None else now
        self._engine_stopped_pressure(now)
        r = self.reading()
        found = self._checker.update(r, now)
        self._on_flags(found)
        flags = [{"message": f.message, "basis": f.basis} for f in found]
        if r.rpm and r.rpm > 0:
            self._history.append((now, TimingReading(r.rpm, r.advance, r.map_kpa)))
            while self._history and now - self._history[0][0] > HISTORY_S:
                self._history.pop(0)
        a = self._checker.rpm_only_advance(r)
        if r.rpm is not None and a is not None:
            self._trail = (self._trail + [[r.rpm, a, self._checker.out_of_range(r)]])[-TRAIL:]
        elif r.rpm is None:
            self._trail = []
        if not self._active and not flags and not self._flags:
            return              # nothing on screen needs the rest; the checks and history above still run
        on = self._curve.advance_at(r.rpm, r.map_kpa) if r.rpm is not None and r.map_kpa is not None else None
        c = self._curve
        live = {
            "rpm": r.rpm, "advance": r.advance, "map": r.map_kpa, "onCurve": on,
            "difference": None if on is None or r.advance is None else r.advance - on,
            "vacuumPart": None if r.map_kpa is None or not c.vacuum else _interp(c.vacuum, r.map_kpa),
            "vacuumActive": bool(c.vacuum) and r.rpm is not None and r.rpm >= c.vacuum_start_rpm,
            "outOfRange": self._checker.out_of_range(r),
            # where the reading should land: the RPM curve plus vacuum at this pressure
            "total": [] if r.map_kpa is None else
                     [[x, c.advance_at(x, r.map_kpa)] for x in range(0, int(RPM_TOP) + 1, 50)],
        }
        if flags != self._flags or live != self._live or self._trail:
            self._flags, self._live = flags, live
            self.liveChanged.emit()

    # plot (changes with the engine) ---------------------------------------------------------
    def _plot(self):
        c, e = self._curve, self._checker.engine
        span = e.rpm_range if e else None
        top = max([y for _, y in c.vacuum] or [0])
        return {
            "curveName": self._name, "note": self._note, "curveId": self._s._v.get("curve") or DEFAULT_ID,
            "engine": self._s.engineName, "basis": basis(e) if e else "",
            "rpmCurve": [[x, _interp(c.advance, x)] for x in [0.0] + [p[0] for p in c.advance if 0 < p[0] < RPM_TOP] + [RPM_TOP]],
            "rpmNodes": [list(p) for p in c.advance if p[0] <= RPM_TOP],
            "vacuumCurve": [[x, _interp(c.vacuum, x)] for x in [0.0] + [p[0] for p in c.vacuum if 0 < p[0] < MAP_TOP] + [MAP_TOP]]
                           if c.vacuum else [],
            "vacuumNodes": [list(p) for p in c.vacuum],
            "vacuumStart": c.vacuum_start_rpm,
            "vacuumTop": max(10.0, -(-top // 10) * 10),
            "band": [[x, lo, hi] for x, (lo, hi) in e.sampled_band(100)] if e else [],
            "published": [list(p) for p in e.published_points] if e else [],
            "verified": bool(e and e.is_verified),
            "span": list(span) if span else [],
        }

    def _live_v(self):
        return dict(self._live, flags=self._flags, trail=self._trail)

    @property
    def curve(self) -> Curve:
        return self._curve

    def forget_readings(self):
        """After the demo: its simulated readings mustn't count toward the assessment."""
        self._history.clear()
        self._trail = []
        self._checker._since.clear()

    @Slot(result="QVariantMap")
    def assess(self):
        a = self._checker.assess([r for _, r in self._history])
        seconds = time.monotonic() - self._history[0][0] if self._history else 0
        if a is None:
            return {"advice": ["Pick an engine in Settings first."], "notes": [], "basis": "", "used": 0, "total": 0,
                    "seconds": seconds, "rows": []}
        return {"advice": a.advice, "notes": a.notes, "basis": a.basis, "used": a.used, "total": a.total,
                "seconds": seconds,
                "rows": [{"rpm": r.rpm, "count": r.count, "measured": r.measured, "lo": r.range[0], "hi": r.range[1],
                          "change": r.change} for r in a.rows]}

    def _get_active(self):
        return self._active

    def _set_active(self, on: bool):
        self._active = on
        if on:
            self.run()

    # curve picker -----------------------------------------------------------------------
    curvesChanged = Signal()

    MINE = "My curves"      # .123 files straight in the curves folder, plus the default

    def _curve_list(self):
        """Every curve, with the group it's shown under: My curves, then a folder per automaker.
        Read once and kept: QML asks for it often, and reading the files every time froze a Pi 3."""
        if self._curves is None:
            if self._loading:            # first read still going: just the default until it's done
                return self._scan_files([])
            self._curves = self._scan()
        return self._curves

    def _files(self) -> list[Path]:
        if not self._dir.is_dir():
            return []
        files = sorted(self._dir.glob("*.123"), key=lambda p: p.name.lower())
        for d in sorted((d for d in self._dir.iterdir() if d.is_dir()), key=lambda d: d.name.lower()):
            files += sorted(d.glob("*.123"), key=lambda p: p.name.lower())
        return files

    def _scan(self):
        return self._scan_files(self._files())

    def _scan_files(self, files: list[Path], progress=None):
        out = [{"id": DEFAULT_ID, "name": "Default curve", "detail": "Plausible MGB curve, for the simulator",
                "group": self.MINE}]
        for k, p in enumerate(files):
            if progress and k % 8 == 0:
                progress(k)
            mine = p.parent == self._dir
            name, notes = p.stem, ""
            try:
                root = ET.parse(p).getroot()            # once: the curve and its title come from it
                c = Curve.from_xml(root)
                detail = (f"Vacuum from {c.vacuum_start_rpm:,.0f} rpm" if c.vacuum else "No vacuum curve") \
                    + f" · limit {c.max_rpm:,.0f} rpm"
                # the preset collection titles each curve in its Description; your own files keep their names
                desc = root.find("Description")
                if desc is not None:
                    notes = (desc.findtext("Notes") or "").strip()
                    if not mine:
                        name = (desc.findtext("Model") or "").strip() or name
            except Exception:  # noqa: BLE001 — a damaged file is listed, not fatal
                detail = "Can't be read"
            out.append({"id": str(p), "name": name, "detail": detail, "notes": notes,
                        "group": self.MINE if mine else p.parent.name})
        # each maker's curves in title order (brand · model · distributor); the default stays first
        return out[:1] + sorted(out[1:], key=lambda c: (c["group"] != self.MINE, c["group"].lower(), c["name"].lower()))

    def _groups(self):
        seen: list[str] = []
        for c in self._curve_list():
            if c["group"] not in seen:
                seen.append(c["group"])
        return seen

    def _load(self, id: str) -> Curve:
        if id == DEFAULT_ID:
            return DEFAULT
        p = Path(id)
        if self._dir not in (p.parent, p.parent.parent) or p.suffix != ".123":   # only the curves folder and its makers
            raise ValueError("not a curve in the curves folder")
        return Curve.load(p)

    @Slot(str, result="QVariantMap")
    def preview(self, id: str):
        try:
            c = self._load(id)
        except Exception as e:  # noqa: BLE001
            return {"error": f"Couldn't read this curve: {e}"}
        return {"advance": [[x, _interp(c.advance, x)] for x in [0.0] + [p[0] for p in c.advance if 0 < p[0] < RPM_TOP] + [RPM_TOP]],
                "vacuum": [[x, _interp(c.vacuum, x)] for x in [0.0] + [p[0] for p in c.vacuum if 0 < p[0] < MAP_TOP] + [MAP_TOP]]
                          if c.vacuum else [],
                "vacuumStart": c.vacuum_start_rpm, "maxRpm": c.max_rpm}

    @Slot(str, result=bool)
    def useCurve(self, id: str) -> bool:
        try:
            c = self._load(id)
        except Exception:  # noqa: BLE001
            return False
        from_file = id != DEFAULT_ID
        self._curve, self._name = c, Path(id).stem if from_file else "Default curve"
        self._note = curve_note(self._simulated, from_file)
        self._checker.curve = c if (self._simulated or from_file) else None
        self._checker._since.clear()
        self._s._v["curve"] = id if from_file else ""
        self._s._save()
        if self._on_curve:
            self._on_curve(c)
        self.plotChanged.emit()
        self.run()
        return True

    @Slot()
    def refreshCurves(self):
        """When the picker opens, so files copied in since show up, and once soon after start-up.
        Reads in the background and reports progress, so a Pi 3 reading hundreds of files doesn't
        look frozen. Reading 424 files takes ~6.6 s in the running dash on a Pi 3 (the thread
        competes with the screen), and taps lag meanwhile, so an unchanged folder isn't re-read."""
        if self._loading:
            return
        files = self._files()
        sig = [(p, p.stat().st_mtime_ns, p.stat().st_size) for p in files]
        if self._curves is not None and sig == self._sig:
            return
        self._loading, self._load_done, self._load_total = True, 0, len(files)
        self.loadingChanged.emit()

        def work():
            fresh = self._scan_files(files, progress=self._progress.emit)
            self._sig = sig
            self._loaded.emit(fresh)
        threading.Thread(target=work, daemon=True).start()

    _progress = Signal(int)          # from the reading thread; Qt delivers it on the main thread
    _loaded = Signal(list)
    loadingChanged = Signal()

    def _on_progress(self, done: int):
        self._load_done = done
        self.loadingChanged.emit()

    def _on_loaded(self, fresh: list):
        self._loading = False
        self.loadingChanged.emit()
        if fresh != self._curves:
            self._curves = fresh
            self.curvesChanged.emit()

    loading = Property(bool, lambda s: s._loading, notify=loadingChanged)
    loadDone = Property(int, lambda s: s._load_done, notify=loadingChanged)
    loadTotal = Property(int, lambda s: s._load_total, notify=loadingChanged)

    curveList = Property("QVariantList", _curve_list, notify=curvesChanged)
    curveGroups = Property("QVariantList", _groups, notify=curvesChanged)
    curvesFolder = Property(str, lambda s: str(s._dir).replace(str(Path.home()), "~"), constant=True)
    plot = Property("QVariantMap", _plot, notify=plotChanged)
    active = Property(bool, _get_active, _set_active)
    live = Property("QVariantMap", _live_v, notify=liveChanged)


def _decimate(s: list[list[float]], n: int) -> list[list[float]]:
    """At most ~n points, keeping each bucket's min and max so spikes survive (as FrameLog.swift)."""
    if len(s) <= n or n < 2:
        return s
    bucket = -(-len(s) // (n // 2))
    out = []
    for i in range(0, len(s), bucket):
        sl = s[i:i + bucket]
        lo, hi = min(sl, key=lambda p: p[1]), max(sl, key=lambda p: p[1])
        out += [lo, hi] if lo[0] <= hi[0] else [hi, lo]
    return out


def series(records: list[tuple[float, bytes]]) -> dict[str, list[list[float]]]:
    out: dict[str, list[list[float]]] = {}
    for t, payload in records:
        try:
            frames = list(split(payload))
        except FrameError:
            continue
        for f in frames:
            try:
                d = decode(parse(f))
            except FrameError:
                continue
            if d:
                out.setdefault(d[0], []).append([t, d[1]])
    return out


class Warnings(QObject):
    """The CHECK lamp and its screen: the live checks' problems this run. The lamp is lit while a
    problem is present, or one has come and gone since the Checks screen was last open. Same rules
    as CheckLamp.swift, tested from testdata/vectors.json ("check_lamp")."""

    changed = Signal()

    def __init__(self, clock=time.time):
        super().__init__()
        self._clock = clock
        self._items: dict[str, dict] = {}       # kind -> what was found, this run
        self._active: set[str] = set()
        self._unseen: set[str] = set()

    def feed(self, flags, now: float | None = None) -> None:
        """The checker's flags, four times a second."""
        if not flags and not self._active:
            return
        now = self._clock() if now is None else now
        kinds = {f.kind for f in flags}
        new, before = kinds - self._active, [dict(e) for e in self._items.values()]
        for f in flags:
            title, remedy = REMEDY.get(f.kind, (f.kind, ""))
            e = self._items.setdefault(f.kind, {"kind": f.kind, "title": title, "remedy": remedy, "first_t": now, "count": 0})
            if f.kind in new:
                e["count"] += 1
                e["last_t"] = now
            e["diagnosis"], e["basis"] = f.message, f.basis
        self._unseen |= new
        gone = self._active - kinds
        self._active = kinds
        if new or gone or before != list(self._items.values()):
            self.changed.emit()

    @Slot()
    def acknowledge(self):
        """The Checks screen is showing: what's on it has been seen."""
        if self._unseen:
            self._unseen.clear()
            self.changed.emit()

    @Slot()
    def clearEarlier(self):
        """The Checks screen's CLEAR EARLIER: drops the problems that have cleared. Present ones stay."""
        if any(k not in self._active for k in self._items):
            self._items = {k: e for k, e in self._items.items() if k in self._active}
            self._unseen &= self._active
            self.changed.emit()

    def clear(self):
        """After the demo: its simulated problems aren't the car's."""
        self._items.clear(); self._active.clear(); self._unseen.clear()
        self.changed.emit()

    def ordered(self) -> list[dict]:
        """Present problems in check order, then cleared ones, latest first."""
        order = {k: i for i, k in enumerate(KINDS)}
        rank = lambda e: order.get(e["kind"], 99)
        now = sorted((e for k, e in self._items.items() if k in self._active), key=rank)
        past = sorted((e for k, e in self._items.items() if k not in self._active), key=lambda e: (-e["last_t"], rank(e)))
        return [dict(e, now=e["kind"] in self._active) for e in now + past]

    def _items_v(self):
        hm = lambda t: datetime.fromtimestamp(t).strftime("%H:%M")
        return [dict(e, first=hm(e["first_t"]), last=hm(e["last_t"])) for e in self.ordered()]

    lit = Property(bool, lambda s: bool(s._active or s._unseen), notify=changed)
    items = Property("QVariantList", _items_v, notify=changed)


class LogsModel(QObject):
    """Drive logs in ~/123 Logs, newest first. The same format opens on the Mac."""

    logsChanged = Signal()

    def __init__(self, folder: Path = LOGS, settings: Settings | None = None):
        super().__init__()
        self._dir, self._s = folder, settings

    def _logs(self):
        files = sorted(self._dir.glob("drive-*.log"), key=lambda p: p.stat().st_mtime, reverse=True) if self._dir.is_dir() else []
        return [{"name": p.name, "kb": round(p.stat().st_size / 1024),
                 "when": datetime.fromtimestamp(p.stat().st_mtime).strftime("%b %-d, %H:%M")} for p in files]

    @Slot()
    def refresh(self):
        self.logsChanged.emit()

    @Slot(str, result="QVariantMap")
    def open(self, name: str):
        p = self._dir / Path(name).name          # names only: never a path from the screen
        try:
            recs = read_log(p)
        except (OSError, ValueError):
            return {"name": name, "error": "Couldn't read this log: it's damaged or isn't a drive log."}
        s = series(recs)
        vac = [[t, max(0.0, (BARO_KPA - m) / KPA_PER_INHG)] for t, m in s.get("map_kpa", [])]
        return {"name": name, "frames": len(recs), "seconds": recs[-1][0] if recs else 0,
                "summary": summarize(recs, self._s.cal if self._s else Calibration()),
                "charts": [{"title": t, "unit": u, "points": _decimate(pts, 360)} for t, u, pts in (
                    ("RPM", "rpm", s.get("rpm", [])), ("Advance", "°", s.get("advance_deg", [])),
                    ("Vacuum", "inHg", vac), ("Battery", "V", s.get("voltage_v", [])))]}

    logs = Property("QVariantList", _logs, notify=logsChanged)


class DriveRecorder:
    """Records a drive to ~/123 Logs while the link is live, one file per run of the dash.
    The Pi powers off at key-off, so a run is a drive."""

    def __init__(self, settings: Settings, is_live, folder: Path = LOGS, clock=time.monotonic):
        self._s, self._is_live, self._dir, self._clock = settings, is_live, folder, clock
        self._fp = None
        self._logger: FrameLogger | None = None

    def write(self, payload: bytes):
        if not (self._s.record and self._is_live()):
            return
        if self._logger is None:
            try:
                self._dir.mkdir(parents=True, exist_ok=True)
                path = self._dir / datetime.now().strftime("drive-%Y-%m-%dT%H-%M-%S.log")
                self._fp = open(path, "a")
                self._fp.write("# 123 On Pi · Live 123\\TUNE+\n")
                self._logger = FrameLogger(self._fp, self._clock)
                log.info("recording to %s", path)
            except OSError as e:
                log.warning("can't record the drive: %s", e)
                self._s.setRecord(False)
                return
        self._logger.write(payload)

    def flush(self):
        if self._fp:
            self._fp.flush()

    def close(self):
        if self._fp:
            self._fp.close()
