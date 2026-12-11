"""123 On Pi dashboard.

    python -m dash.app --source sim                 # simulated engine
    python -m dash.app --source replay --file x.log # replay a frame log
    python -m dash.app --source ble [--address MAC] # live 123\\TUNE+
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

import json
import shlex
import subprocess
import time

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QFontDatabase, QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow  # noqa: F401 — makes rootObjects() return QQuickWindow
import qasync

from dash.pages import CurvesModel, DriveRecorder, LogsModel, Settings, Warnings, curve_note
from tune123.curve import DEFAULT, Curve
from tune123.link import LinkState, LinkStatus
from tune123.protocol import FrameStream
from tune123.sources.replay import FrameLogger
from tune123.telemetry import Telemetry
from tune123.timing import EngineDatabase

STALE_AFTER_S = 1.0      # gauges fall to rest
NO_DATA_AFTER_S = 3.0    # connected but silent this long → red "NO DATA"
QML = Path(__file__).parent / "qml" / "Main.qml"
ASSETS = Path(__file__).resolve().parent.parent / "assets"
MANUAL_URL = "endogenllc.com/123onpi"      # product page, which links the manual PDF


class TelemetryModel(QObject):
    """Exposes telemetry to QML with one change signal per field, so a frame for one
    field only re-evaluates the gauge that shows it (frames arrive ~50/s, one field each)."""

    rpmChanged, advanceChanged, vacuumChanged = Signal(), Signal(), Signal()
    voltsChanged, ampsChanged, tempCChanged = Signal(), Signal(), Signal()
    staleChanged, linkChanged, nightChanged = Signal(), Signal(), Signal()

    _SIGNAL_FOR_FIELD = {"rpm": "rpmChanged", "advance_deg": "advanceChanged", "map_kpa": "vacuumChanged",
                         "voltage_v": "voltsChanged", "current_a": "ampsChanged", "temp_c": "tempCChanged"}

    def __init__(self, tel: Telemetry, link: LinkStatus, cal=None):
        super().__init__()
        self._t = tel
        self._cal = cal              # owner's voltage trim, applied to the battery gauge
        self._stale = True
        self._link = link                       # as reported by the source
        self._link_since = time.monotonic()
        self._shown = link                      # what the dash displays (may be NO_DATA)
        self._night = False
        self._override: LinkStatus | None = None    # e.g. key-off countdown
        self._timer = QTimer(self, interval=250, timeout=self._check_stale)
        self._timer.start()

    def _v(self, k: str) -> float:
        return float(self._t.values.get(k, 0.0))

    def _set_stale(self, stale: bool):
        if stale != self._stale:
            self._stale = stale
            self.staleChanged.emit()

    def set_link(self, status: LinkStatus):
        if status != self._link:
            self._link, self._link_since = status, time.monotonic()
            self._update_shown()

    @property
    def link_state(self) -> LinkState:
        return self._link.state

    def set_override(self, status: LinkStatus | None):
        self._override = status
        self._update_shown()

    def _update_shown(self):
        shown = self._link
        silent = min(self._t.age("rpm"), time.monotonic() - self._link_since)
        if self._link.state in (LinkState.LIVE, LinkState.STARTING) and silent > NO_DATA_AFTER_S:
            shown = LinkStatus(LinkState.NO_DATA, "Connected, but the 123 isn't sending data")
        if self._override:
            shown = self._override
        if shown != self._shown:
            self._shown = shown
            self.linkChanged.emit()

    def _check_stale(self):
        self._set_stale(self._t.age("rpm") > STALE_AFTER_S)
        self._update_shown()

    def fields_changed(self, names: list[str]):
        for n in names:
            sig = self._SIGNAL_FOR_FIELD.get(n)
            if sig:
                getattr(self, sig).emit()
        if self._stale and "rpm" in names:
            self._set_stale(False)
            self._update_shown()

    rpm = Property(float, lambda s: s._v("rpm"), notify=rpmChanged)
    advance = Property(float, lambda s: s._v("advance_deg"), notify=advanceChanged)
    vacuum = Property(float, lambda s: s._t.vacuum_inhg or 0.0, notify=vacuumChanged)
    volts = Property(float, lambda s: s._v("voltage_v") + (s._cal.volts_offset if s._cal else 0.0), notify=voltsChanged)
    rawVolts = Property(float, lambda s: s._v("voltage_v"), notify=voltsChanged)      # what the unit reports
    amps = Property(float, lambda s: s._v("current_a"), notify=ampsChanged)
    tempC = Property(float, lambda s: s._v("temp_c"), notify=tempCChanged)
    stale = Property(bool, lambda s: s._stale, notify=staleChanged)
    @Slot(bool)
    def set_night(self, on: bool):
        if on != self._night:
            self._night = on
            logging.getLogger(__name__).info("night mode %s", "on" if on else "off")
            self.nightChanged.emit()

    @Slot()
    def toggleNight(self):
        self.set_night(not self._night)

    night = Property(bool, lambda s: s._night, notify=nightChanged)
    linkHeadline = Property(str, lambda s: s._shown.headline, notify=linkChanged)
    linkDetail = Property(str, lambda s: s._shown.detail, notify=linkChanged)
    lamp = Property(str, lambda s: s._shown.lamp, notify=linkChanged)


class Demo(QObject):
    """About → DEMO: the simulated engine drives every gauge and graph until the screen is touched,
    then the real source starts again."""

    activeChanged = Signal()

    def __init__(self, start, stop):
        super().__init__()
        self._start, self._stop, self._active = start, stop, False

    @Slot()
    def start(self):
        if not self._active:
            self._active = True
            self._start()
            self.activeChanged.emit()

    @Slot()
    def stop(self):
        if self._active:
            self._active = False
            self._stop()
            self.activeChanged.emit()

    active = Property(bool, lambda s: s._active, notify=activeChanged)


def bluetooth_log(path: Path) -> None:
    """Every step of every connection attempt, with bleak's own detail, in a file that survives
    restarts and can't fill the card (2 MB, four old copies). For diagnosing at the garage."""
    from logging.handlers import RotatingFileHandler
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        h = RotatingFileHandler(path, maxBytes=2_000_000, backupCount=4)
    except OSError as e:
        logging.warning("no Bluetooth log: %s", e)
        return
    h.setFormatter(logging.Formatter("%(asctime)s.%(msecs)03d %(levelname)-7s %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S"))
    # bleak's debug detail is mostly noise: D-Bus signals for every device in range while scanning
    # (signal strength) and for every reading once live. Keep its connection steps and anything worse.
    def keep(r):
        if not r.name.startswith("bleak") or r.levelno > logging.DEBUG:
            return True
        m = r.getMessage()
        return not ("received D-Bus signal" in m or "Value" in m or "notification" in m)
    h.addFilter(keep)
    for name, level in (("tune123.sources.ble", logging.INFO), ("bleak", logging.DEBUG)):
        lg = logging.getLogger(name)
        lg.setLevel(level)
        lg.addHandler(h)
    raw = logging.getLogger("tune123.sources.ble.raw")  # the first raw notifications of each connection
    raw.setLevel(logging.INFO)
    raw.addHandler(h)
    raw.propagate = False                             # to the file only, not the system log
    logging.getLogger("bleak").propagate = False      # its debug detail goes to the file, not the system log
    logging.getLogger("tune123.sources.ble").info("--- dash started; Bluetooth log at %s", path)


def about_info() -> dict:
    """Version and build for the About screen. The build is the git commit the Pi runs, when known."""
    from dash import VERSION
    repo = Path(__file__).resolve().parent.parent
    try:
        build = subprocess.run(["git", "-C", str(repo), "rev-parse", "--short", "HEAD"], capture_output=True,
                               text=True, timeout=2).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        build = ""
    # The Pi has no network or keyboard in the car, so About shows the address to visit elsewhere.
    return {"version": VERSION, "build": build, "manualUrl": MANUAL_URL,
            "brandUrl": QUrl.fromLocalFile(str(ASSETS / "brand")).toString()}


def make_source(args, on_status):
    """Returns (source, initial link status). BLE reports its own status changes."""
    if args.source == "sim":
        from tune123.curve import Curve
        from tune123.sources.sim import Engine, SimSource
        curve = Curve.load(args.curve) if args.curve else None
        return (SimSource(Engine(curve=curve) if curve else None),
                LinkStatus(LinkState.SIMULATED, Path(args.curve).name if args.curve else "Simulated engine"))
    if args.source == "replay":
        from tune123.sources.replay import ReplaySource
        return (ReplaySource(args.file, speed=args.speed, loop=not args.once),
                LinkStatus(LinkState.REPLAY, Path(args.file).name))
    from tune123.sources.ble import BleSource
    src = BleSource(address=args.address, on_status=on_status)
    return src, src.status


async def pump(source, tel: Telemetry, model: TelemetryModel, logger: FrameLogger | None):
    """Notifications → byte stream → live frames. Only valid live frames are decoded and
    logged; command replies (including the security block) are dropped unread."""
    stream = FrameStream()
    async for payload in source.notifications():
        changed: list[str] = []
        for frame in stream.feed(payload):
            if logger:
                logger.write(frame)
            changed += tel.feed(frame)
        if changed:
            model.fields_changed(changed)
    if model.link_state is LinkState.REPLAY:            # replay ran out (--once)
        model.set_link(LinkStatus(LinkState.STOPPED, "Replay finished"))


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--source", choices=["sim", "replay", "ble"], default="sim")
    p.add_argument("--file", help="frame log for --source replay")
    p.add_argument("--speed", type=float, default=1.0)
    p.add_argument("--once", action="store_true", help="replay without looping")
    p.add_argument("--curve", help=".123 curve file for the simulator")
    p.add_argument("--address", help="BLE MAC of the 123\\TUNE+")
    p.add_argument("--log", help="append raw frames to this file")
    p.add_argument("--fullscreen", action="store_true")
    p.add_argument("--demo", action="store_true",
                   help="start in the demo (as About → DEMO): runs until the screen is touched")
    p.add_argument("--rotate", type=int, choices=[0, 90, 180, 270],
                   help="turn the picture (default: 90 on a portrait screen such as Touch Display 2)")
    p.add_argument("--page", choices=["gauges", "checks", "curves", "logs", "calibrate", "settings", "about"], default="gauges",
                   help="screen to open on (the menu reaches the others)")
    p.add_argument("--size", default="1280x720")
    p.add_argument("--screenshot", help="render, save PNG after --after s, exit")
    p.add_argument("--after", type=float, default=12.0)
    p.add_argument("--night", choices=["off", "on"], default="off", help="initial night mode")
    p.add_argument("--night-pin", type=int, metavar="BCM",
                   help="GPIO (BCM number) wired via optocoupler to the panel-light circuit")
    p.add_argument("--night-active-high", action="store_true",
                   help="night when the pin is HIGH (default: LOW = lights on, pulled up)")
    p.add_argument("--ignition-pin", type=int, metavar="BCM",
                   help="GPIO (BCM number) wired via optocoupler to an ignition-switched feed; "
                        "key off → clean shutdown")
    p.add_argument("--ignition-active-high", action="store_true",
                   help="ignition ON when the pin is HIGH (default: LOW = on, pulled up)")
    p.add_argument("--shutdown-delay", type=int, default=5, metavar="S",
                   help="seconds the key must stay off before shutting down (default 5)")
    p.add_argument("--shutdown-cmd", default="systemctl poweroff",
                   help="command run at key-off (default: systemctl poweroff)")
    p.add_argument("--bench", type=float, metavar="SECONDS",
                   help="run for SECONDS, print frame rate and process CPU use, exit")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO)

    app = QGuiApplication(sys.argv)
    loop = qasync.QEventLoop(app)
    asyncio.set_event_loop(loop)

    if args.source == "ble":
        from dash.pages import LOGS
        bluetooth_log(LOGS / "bluetooth.log")
    tel = Telemetry()
    holder: dict = {}
    source, link = make_source(args, on_status=lambda s: holder["model"].set_link(s))
    model = holder["model"] = TelemetryModel(tel, link)

    async def power_off():
        recorder.flush()
        if log_fp:
            log_fp.flush()
        logging.warning("running: %s", args.shutdown_cmd)
        proc = await asyncio.create_subprocess_exec(*shlex.split(args.shutdown_cmd))
        await proc.wait()

    from tune123.sources.ble import STATE_FILE
    db = EngineDatabase.load(ASSETS / "engines.json")
    manifest = json.loads((ASSETS / "gauges" / "manifest.json").read_text())
    settings = Settings(db, state_file=STATE_FILE if args.source == "ble" else None,
                        on_shutdown=lambda: asyncio.ensure_future(power_off()), palette=manifest.get("palette"))
    current = {"source": source, "task": None}
    settings.unitForgotten.connect(lambda: setattr(current["source"], "address", None))
    model._cal = settings.cal          # voltage trim for the battery gauge

    # Night: the panel-light input (or --night) unless Settings forces day or night.
    lights = {"on": args.night == "on"}

    def apply_night(*_):
        mode = settings.nightMode
        model.set_night(lights["on"] if mode == "auto" else mode == "night")

    def panel_lights(on: bool):
        lights["on"] = on
        apply_night()
    settings.changed.connect(apply_night)
    inputs = []
    if args.night_pin is not None:
        try:
            from dash.gpio_input import GpioInput
            night_input = GpioInput(args.night_pin, "night", active_low=not args.night_active_high)
            night_input.changed.connect(panel_lights)
            lights["on"] = night_input.active
            inputs.append(night_input)
        except Exception as e:  # noqa: BLE001 — no GPIO (e.g. on a laptop): keep going
            logging.warning("night input unavailable: %s", e)
    apply_night()

    # The default curve on a live link is only a picture: checks run against a curve only when
    # the simulator runs it or it was loaded from the owner's file.
    # --curve, else the one last chosen in the curve picker
    chosen = args.curve or settings._v.get("curve") or ""
    try:
        curve = Curve.load(chosen) if chosen else DEFAULT
    except Exception as e:  # noqa: BLE001 — a moved or damaged file: fall back to the default
        logging.warning("can't load curve %s: %s", chosen, e)
        chosen, curve = "", DEFAULT
    if args.source == "sim" and chosen:
        source.engine.curve = curve
    warnings = Warnings()
    curves = CurvesModel(tel, lambda: model.stale, settings, curve,
                         Path(chosen).stem if chosen else "Default curve",
                         checked=args.source == "sim" or bool(chosen), note=curve_note(args.source == "sim", bool(chosen)),
                         live_unit=args.source == "ble", simulated=args.source == "sim",
                         on_curve=(lambda c: setattr(source.engine, "curve", c)) if args.source == "sim" else None,
                         on_flags=warnings.feed)
    # read the curve list once, after start-up settles, so the picker opens ready
    QTimer.singleShot(8000, curves.refreshCurves)
    logs = LogsModel(settings=settings)
    recorder = DriveRecorder(settings, lambda: model.link_state is LinkState.LIVE)

    for f in (ASSETS / "fonts").glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(f))

    engine = QQmlApplicationEngine()
    ctx = engine.rootContext()
    ctx.setContextProperty("telemetry", model)
    ctx.setContextProperty("manifest", manifest)
    ctx.setContextProperty("rotateArg", -1 if args.rotate is None else args.rotate)
    ctx.setContextProperty("about", about_info())
    ctx.setContextProperty("settings", settings)
    ctx.setContextProperty("curves", curves)
    ctx.setContextProperty("logs", logs)
    ctx.setContextProperty("warnings", warnings)
    ctx.setContextProperty("assetsUrl", QUrl.fromLocalFile(str(ASSETS / "gauges")).toString())
    # the demo's start and stop are defined further down, once the pump exists
    demo = Demo(lambda: demo_start(), lambda: demo_stop())
    ctx.setContextProperty("demo", demo)
    engine.load(QUrl.fromLocalFile(str(QML)))
    if not engine.rootObjects():
        sys.exit("QML failed to load")
    win = engine.rootObjects()[0]
    w, h = map(int, args.size.split("x"))
    win.resize(w, h)
    win.setProperty("page", args.page)
    if args.fullscreen:
        win.showFullScreen()

    log_fp = open(args.log, "a") if args.log else None

    if args.ignition_pin is not None:
        from tune123.keyoff import KeyOffMonitor

        def countdown(left):
            model.set_override(None if left is None else LinkStatus(
                LinkState.SHUTTING_DOWN, "Shutting down…" if left == 0 else f"Shutting down in {left} s"))

        keyoff = KeyOffMonitor(power_off, countdown, delay_s=args.shutdown_delay)
        try:
            from dash.gpio_input import GpioInput
            ign = GpioInput(args.ignition_pin, "ignition", active_low=not args.ignition_active_high)
            ign.changed.connect(keyoff.ignition)
            inputs.append(ign)
            if not ign.active:
                logging.warning("ignition reads OFF at start-up; not shutting down until it has been on")
        except Exception as e:  # noqa: BLE001
            logging.warning("ignition input unavailable: %s", e)
    logger = FrameLogger(log_fp) if log_fp else recorder

    def run(src, log):
        """Feed the gauges from `src`, stopping whatever fed them before."""
        if current["task"]:
            current["task"].cancel()
        current["source"] = src
        current["task"] = loop.create_task(pump(src, tel, model, log))

    def capture_now():
        """Settings → CAPTURE: reconnect once with the start-up replies saved (never 11@)."""
        from tune123.sources.ble import CAPTURES, BleSource
        src = BleSource(address=args.address, on_status=lambda s: holder["model"].set_link(s),
                        capture_to=CAPTURES, on_capture=settings.capture_done)
        model.set_link(src.status)
        run(src, logger)

    if args.source == "ble":
        settings.set_capture_handler(capture_now)

    def demo_start():
        from tune123.sources.sim import Engine, SimSource
        run(SimSource(Engine(curve=curves.curve, faults=True)), None)   # not recorded as a drive
        model.set_link(LinkStatus(LinkState.SIMULATED, "Demo · touch the screen to stop"))

    def demo_stop():
        # a fresh source: the old Bluetooth session was closed when the demo started
        src, link = make_source(args, on_status=lambda s: holder["model"].set_link(s))
        if args.source == "sim" and getattr(source, "engine", None):
            src.engine.curve = curves.curve
        curves.forget_readings()
        warnings.clear()
        model.set_link(link)
        run(src, logger)

    run(source, logger)
    if args.demo:
        QTimer.singleShot(0, demo.start)

    if args.screenshot:
        def shoot():
            try:
                win.grabWindow().save(args.screenshot)
            finally:
                app.quit()
        QTimer.singleShot(int(args.after * 1000), shoot)

    if args.bench:
        frames = [0]
        win.frameSwapped.connect(lambda: frames.__setitem__(0, frames[0] + 1))

        def start_bench():          # skip start-up (image decode, first layout)
            frames[0] = 0
            t0, c0 = time.monotonic(), time.process_time()

            def report():
                dt, dc = time.monotonic() - t0, time.process_time() - c0
                print(f"bench: {frames[0] / dt:.1f} fps, process CPU {100 * dc / dt:.1f}% of one core "
                      f"over {dt:.0f}s ({tel.frames_ok} frames decoded)", flush=True)
                app.quit()
            QTimer.singleShot(int(args.bench * 1000), report)
        QTimer.singleShot(3000, start_bench)

    with loop:
        loop.run_forever()
    if current["task"]:
        current["task"].cancel()
    for i in inputs:
        i.close()
    recorder.close()
    if log_fp:
        log_fp.close()


if __name__ == "__main__":
    main()
