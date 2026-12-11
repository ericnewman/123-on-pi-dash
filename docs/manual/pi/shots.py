"""Render the 123 On Pi manual screenshots offscreen, from the repo root:
    QT_QPA_PLATFORM=offscreen .venv/bin/python docs/manual/pi/shots.py docs/manual/pi/screenshots
"""
import asyncio, json, sys
from pathlib import Path
sys.path.insert(0, ".")
from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QFontDatabase, QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
import qasync
import dash.app as d
from tune123.link import LinkState as L, LinkStatus as LS
from tune123.telemetry import Telemetry
from tune123.sources.sim import SimSource
from PySide6.QtGui import QImage, QPainter

out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
app = QGuiApplication(sys.argv); loop = qasync.QEventLoop(app); asyncio.set_event_loop(loop)
tel = Telemetry(); model = d.TelemetryModel(tel, LS(L.SEARCHING, "Looking for the 123\\TUNE+ — ignition on?"))
for f in (d.ASSETS / "fonts").glob("*.ttf"): QFontDatabase.addApplicationFont(str(f))
eng = QQmlApplicationEngine(); ctx = eng.rootContext()
ctx.setContextProperty("telemetry", model)
ctx.setContextProperty("manifest", json.loads((d.ASSETS / "gauges" / "manifest.json").read_text()))
ctx.setContextProperty("assetsUrl", QUrl.fromLocalFile(str(d.ASSETS / "gauges")).toString())
eng.load(QUrl.fromLocalFile(str(d.QML))); win = eng.rootObjects()[0]; win.resize(1280, 720)

STATES = [(L.SEARCHING, "Looking for the 123\\TUNE+ — ignition on?"), (L.CONNECTING, "C4:BE:84:00:00:00"),
          (L.STARTING, "Requesting live data"), (L.LIVE, ""),
          (L.NO_DATA, "Connected, but the 123 isn't sending data"), (L.RETRYING, "Lost connection to the 123 · retry in 2 s"),
          (L.BT_UNAVAILABLE, "Bluetooth adapter is off"), (L.SHUTTING_DOWN, "Shutting down in 3 s")]
OTHER = [(L.SIMULATED, "Simulated engine"), (L.REPLAY, "drive.log"), (L.STOPPED, "Replay finished")]
CELL = (970, 504, 1250, 679)   # status panel at 1280x720

async def wait(s): await asyncio.sleep(s)
def grab(name): img = win.grabWindow(); img.save(str(out / name)); return out / name

async def run():
    await wait(3); grab("dash-searching.png")
    loop.create_task(d.pump(SimSource(), tel, model, None)); await wait(8)
    model.set_override(LS(L.LIVE)); await wait(0.5); grab("dash-live.png")
    model.set_night(True); await wait(2.5); grab("dash-night.png"); model.set_night(False); await wait(2.5)
    for fname, states, cols in (("status-states.png", STATES, 4), ("status-other.png", OTHER, 3)):
        cells = []
        for st in states:
            model.set_override(LS(*st)); await wait(0.6); img = win.grabWindow(); cells.append(img.copy(CELL[0], CELL[1], CELL[2] - CELL[0], CELL[3] - CELL[1]))
        w, h = CELL[2] - CELL[0], CELL[3] - CELL[1]; rows = (len(cells) + cols - 1) // cols
        sheet = QImage(w * cols, h * rows, QImage.Format_RGB32); pt = QPainter(sheet)
        for i, c in enumerate(cells): pt.drawImage((i % cols) * w, (i // cols) * h, c)
        pt.end(); sheet.save(str(out / fname))
    app.quit()

loop.create_task(run())
with loop: loop.run_forever()
