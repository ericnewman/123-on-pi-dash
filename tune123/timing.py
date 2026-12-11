"""Published advance for classic British engines (`assets/engines.json`), checks that flag
readings worth a look, and an assessment of recent readings. Mirrors `TimingCheck.swift` and
`TimingAssessment.swift`; `testdata/vectors.json` ("timing") holds the cases both sides pass.

A flag only ever says "check": nothing here can confirm the timing, because the unit reports
the advance it commands, not where the spark actually fires.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

from .calibration import Calibration
from .curve import Curve, _interp
from .telemetry import KPA_PER_INHG

MARGIN = 3.0            # either side of the published range: wear, fuel, reading error
TOP_RPM = 6500.0        # bands stop here; the scope's scale ends at 7000
CUSTOM_ID = "custom"

Band = tuple[float, float]
Point = tuple[float, float]


def _round(v: float) -> float:
    """Half away from zero, like Swift's `rounded()` (Python's round() is half-to-even)."""
    return math.copysign(math.floor(abs(v) + 0.5), v)


def _f0(v: float) -> str:
    return f"{v:.0f}"


def _f1(v: float) -> str:
    return f"{v:.1f}"


@dataclass(frozen=True)
class EngineSpec:
    """One engine's published figures, crank degrees at crank rpm, vacuum disconnected."""
    make: str
    model: str
    engine: str
    market: str
    years: str
    distributor: str
    static_deg: float
    centrifugal: list[list[float]]
    includes_static: str        # "yes", "no" or "unclear": whether centrifugal includes static
    source: str
    confidence: str
    notes: str | None = None

    @property
    def car(self) -> str:
        return f"{self.make} {self.model}"

    @property
    def points(self) -> list[Point]:
        return [(p[0], p[1]) for p in self.centrifugal]

    def band(self, rpm: float, margin: float) -> Band | None:
        """Advance the figures allow at `rpm` as total advance, or None below them. Above the
        last point the last value holds. When a source doesn't say whether static is included,
        the range covers both readings."""
        pts = self.points
        if not pts or rpm < pts[0][0] or rpm > TOP_RPM:
            return None
        c = _interp(pts, rpm)
        if self.includes_static == "yes":
            return (c - margin, c + margin)
        if self.includes_static == "no":
            return (c + self.static_deg - margin, c + self.static_deg + margin)
        return (c - margin, c + self.static_deg + margin)


@dataclass(frozen=True)
class EngineProfile:
    """What the picker selects: one engine, or every engine listed for a car (widest range)."""
    id: str
    name: str
    specs: tuple[EngineSpec, ...]

    @property
    def is_any(self) -> bool:
        return len(self.specs) > 1

    @property
    def is_custom(self) -> bool:
        return self.id == CUSTOM_ID

    @property
    def is_verified(self) -> bool:
        return all(s.confidence != "unverified" for s in self.specs)

    @property
    def rpm_range(self) -> Band | None:
        starts = [s.points[0][0] for s in self.specs if s.points]
        return (max(starts), TOP_RPM) if starts else None

    def band(self, rpm: float) -> Band | None:
        """Union of the specs' ranges, only where every spec has figures."""
        r = [b for s in self.specs if (b := s.band(rpm, MARGIN))]
        if not r or len(r) != len(self.specs):
            return None
        return (min(b[0] for b in r), max(b[1] for b in r))

    @property
    def published_points(self) -> list[Point]:
        """The published points as total advance; both readings when the source doesn't say.
        None for "Any", which would bury the band in dots."""
        if self.is_any or not self.specs:
            return []
        s = self.specs[0]
        out: list[Point] = []
        for x, y in s.points:
            if s.includes_static == "yes":
                out.append((x, y))
            elif s.includes_static == "no":
                out.append((x, y + s.static_deg))
            else:
                out += [(x, y), (x, y + s.static_deg)]
        return out

    def sampled_band(self, step: float = 50) -> list[tuple[float, Band]]:
        r = self.rpm_range
        if r is None:
            return []
        out, x = [], r[0]
        while x <= r[1]:
            if (b := self.band(x)) is not None:
                out.append((x, b))
            x += step
        return out

    @property
    def phrase(self) -> str:
        if self.is_custom:
            return "your reference curve"
        return f"the {self.specs[0].model} engines listed" if self.is_any else self.specs[0].engine

    @staticmethod
    def custom(name: str, points: list[Point]) -> "EngineProfile":
        """The owner's own reference: total advance with vacuum off."""
        spec = EngineSpec("Custom", name, name, "", "", "", 0.0, [[x, y] for x, y in points], "yes",
                          name, "custom")
        return EngineProfile(CUSTOM_ID, f"Custom: {name}", (spec,))


@dataclass(frozen=True)
class EngineDatabase:
    engines: list[EngineSpec]

    @classmethod
    def load(cls, path: str | Path) -> "EngineDatabase":
        return cls([EngineSpec(**e) for e in json.loads(Path(path).read_text())["engines"]])

    @property
    def cars(self) -> list[tuple[str, list[EngineProfile]]]:
        """Profiles grouped by car, in file order. A car with several engines starts with "Any"."""
        by_car: dict[str, list[EngineSpec]] = {}
        for e in self.engines:
            by_car.setdefault(e.car, []).append(e)
        out = []
        for car, specs in by_car.items():
            one = []
            for s in specs:
                shared = sum(o.engine == s.engine for o in specs) > 1
                tail = (f" · {s.distributor}" if shared else "") + (" · unverified" if s.confidence == "unverified" else "")
                one.append(EngineProfile(f"{s.car} {s.engine}" + (f" {s.distributor}" if shared else ""),
                                         f"{s.model} {s.engine}, {s.years}" + tail, (s,)))
            any_ = EngineProfile(f"{car} *", f"Any {specs[0].model} (widest range)", tuple(specs))
            out.append((car, [any_] + one if len(specs) > 1 else one))
        return out

    @property
    def profiles(self) -> list[EngineProfile]:
        return [p for _, ps in self.cars for p in ps]

    def profile(self, id: str) -> EngineProfile | None:
        return next((p for p in self.profiles if p.id == id), None)


# -- checks ---------------------------------------------------------------------------------

MAX_TEMP_C, MAX_VOLTS = 95.0, 15.0      # 123\TUNE+ manual
OFF_CURVE_DEG = 1.5                     # 0.2° wire steps, plus sampling lag
NO_VACUUM_KPA = 95.0                    # above this, too little vacuum to matter (no curve loaded)
IDLE_RPM = (400.0, 1100.0)
MIN_IDLE_VACUUM_INHG, MIN_IDLE_RPM = 15.0, 700.0
MIN_CHARGING_VOLTS, CHARGING_RPM = 13.0, 1500.0
# Tuning values that mean normal running: Eric's unit sends 16 (0x10) when it isn't tuning
# (garage capture, 2026-11-16). Anything else is taken as tuning mode (unverified).
TUNING_NORMAL = frozenset((0, 16))
# Idle steadiness, over the last IDLE_WINDOW_S seconds of idling
IDLE_WINDOW_S, IDLE_RPM_SPREAD, IDLE_INHG_SPREAD = 8.0, 150.0, 3.0
# Hesitation: pressure jumps this much within HES_RISE_S (throttle opening) with RPM steady or
# rising, then RPM falls this far within HES_WATCH_S. Shown for HES_SHOW_S after.
HES_RISE_KPA, HES_RISE_S, HES_MIN_RPM, HES_DROP_RPM, HES_WATCH_S, HES_SHOW_S = 20.0, 0.5, 1000.0, 100.0, 1.0, 15.0
# How long a condition must last before it shows, so revving and gear changes don't flag.
# The idle and hesitation checks carry their own time windows.
HOLD = {"curveOutsideRange": 0.0, "idleVacuumLow": 8.0, "idleSlow": 8.0, "chargingLow": 10.0,
        "tuningMode": 0.0, "idleUnsteady": 0.0, "hesitation": 0.0}
DEFAULT_HOLD = 3.0
KINDS = ("unitHot", "supplyHigh", "chargingLow", "tuningMode", "curveOutsideRange", "offCurve",
         "advanceOutsideRange", "idleVacuumLow", "idleSlow", "idleUnsteady", "hesitation")   # the order flags come out in
# For the CHECK lamp's screen: a short name and what to do, shared with the Mac and iPhone apps
# (assets/checks.json). The flag's message is the diagnosis.
_CHECKS = json.loads((Path(__file__).resolve().parent.parent / "assets" / "checks.json").read_text())
REMEDY = {k: (v["title"], v["remedy"]) for k, v in _CHECKS["kinds"].items()}


@dataclass(frozen=True)
class TimingFlag:
    kind: str
    message: str
    basis: str          # where the limit comes from, so a flag can't pass for a spec it isn't


@dataclass(frozen=True)
class TimingReading:
    rpm: float | None = None
    advance: float | None = None
    map_kpa: float | None = None
    volts: float | None = None
    temp_c: float | None = None
    tuning: float | None = None         # the unit's tuning-mode value; see TUNING_NORMAL


def basis(engine: EngineProfile | None) -> str:
    head = ("Your reference curve" if engine and engine.is_custom
            else "Unverified published figures" if engine and not engine.is_verified else "Published figures")
    return f"{head}, ±{int(MARGIN)}°"


@dataclass
class TimingChecker:
    engine: EngineProfile | None = None
    curve: Curve | None = None          # what the unit should be running, or None when unknown
    cal: Calibration = field(default_factory=Calibration)
    hesitations: list[tuple[float, float, float]] = field(default_factory=list)  # (time, rpm, drop)
    _since: dict[str, float] = field(default_factory=dict)
    _win: list[tuple[float, float, float]] = field(default_factory=list)          # (time, rpm, kPa)
    _rise: tuple[float, float] | None = None

    def observe(self, r: TimingReading, now: float) -> None:
        """Keeps the recent readings the idle and hesitation checks look at."""
        if r.rpm is None or r.map_kpa is None:
            self._win.clear()
            self._rise = None
            return
        self._win = [w for w in self._win if now - w[0] <= max(IDLE_WINDOW_S, 2 * HES_RISE_S)] + [(now, r.rpm, r.map_kpa)]
        if self._rise:
            t0, rpm0 = self._rise
            if r.rpm <= rpm0 - HES_DROP_RPM:
                self.hesitations.append((now, rpm0, rpm0 - r.rpm))
                self._rise = None
            elif now - t0 >= HES_WATCH_S:
                self._rise = None
            return
        recent = [w for w in self._win if now - w[0] <= HES_RISE_S]
        before = [w for w in self._win if HES_RISE_S < now - w[0] <= 2 * HES_RISE_S]
        steady = not before or r.rpm >= before[0][1] - 50       # RPM falling is a gear change
        if r.rpm >= HES_MIN_RPM and steady and r.map_kpa - min(w[2] for w in recent) >= HES_RISE_KPA:
            self._rise = (now, r.rpm)

    def update(self, r: TimingReading, now: float) -> list[TimingFlag]:
        """Flags whose condition has held long enough, in a fixed order."""
        self.observe(r, now)
        found = self.conditions(r, now)
        kinds = {f.kind for f in found}
        self._since = {k: t for k, t in self._since.items() if k in kinds}
        out = []
        for f in found:
            t = self._since.setdefault(f.kind, now)
            if now - t >= HOLD.get(f.kind, DEFAULT_HOLD):
                out.append(f)
        return out

    def rpm_only_advance(self, r: TimingReading) -> float | None:
        """The advance with the loaded curve's vacuum part taken off; without a curve, only
        readings with almost no vacuum count."""
        if not r.rpm or r.rpm <= 0 or r.advance is None or r.map_kpa is None:
            return None
        c, adv = self.curve, r.advance + self.cal.strobe_offset_deg     # where the spark fires
        if c is not None:
            active = bool(c.vacuum) and r.rpm >= c.vacuum_start_rpm
            return adv - _interp(c.vacuum, r.map_kpa) if active else adv
        return adv if r.map_kpa >= NO_VACUUM_KPA else None

    def out_of_range(self, r: TimingReading) -> bool:
        a = self.rpm_only_advance(r)
        b = self.engine.band(r.rpm) if self.engine and r.rpm is not None else None
        return a is not None and b is not None and not (b[0] <= a <= b[1])

    def curve_outside(self, step: float = 50) -> tuple[float, float, Band] | None:
        """Where the loaded curve's RPM table strays furthest outside the engine's range."""
        if self.curve is None or self.engine is None:
            return None
        worst, worst_by = None, 0.0
        for rpm, (lo, hi) in self.engine.sampled_band(step):
            a = _interp(self.curve.advance, rpm)
            by = max(lo - a, a - hi)
            if by > worst_by:
                worst, worst_by = (rpm, a, (lo, hi)), by
        return worst

    def conditions(self, r: TimingReading, now: float | None = None) -> list[TimingFlag]:
        out: list[TimingFlag] = []
        volts = self.cal.volts(r.volts)
        manual, published, owners = "123\\TUNE+ manual limit", basis(self.engine), "Owner consensus, not a spec"
        e = self.engine

        def allow() -> str:
            return "Your reference curve allows" if e.is_custom else f"Published figures for {e.phrase} allow"

        if r.temp_c is not None and r.temp_c > MAX_TEMP_C:
            out.append(TimingFlag("unitHot", f"Check the unit's temperature: {_f0(r.temp_c)} °C, over the 95 °C limit.", manual))
        if volts is not None and volts > MAX_VOLTS:
            out.append(TimingFlag("supplyHigh", f"Check the charging system: {_f1(volts)} V at the unit, over the 15 V limit.", manual))
        if volts is not None and (r.rpm or 0) >= CHARGING_RPM and volts < MIN_CHARGING_VOLTS:
            out.append(TimingFlag("chargingLow", f"Check the charging system: {_f1(volts)} V at {_f0(r.rpm)} rpm. "
                                  "A charging system usually holds 13.5–14.5 V.", owners))
        if r.tuning is not None and r.tuning not in TUNING_NORMAL:
            out.append(TimingFlag("tuningMode", f"The unit reports tuning mode (value {_f0(r.tuning)}), which can shift the advance "
                                  "by up to 10°. Checks against the curve and the published range may be off until it's off.",
                                  "Unit report; what the value means is unverified"))
        if e and (w := self.curve_outside()):
            rpm, adv, (lo, hi) = w
            out.append(TimingFlag("curveOutsideRange", f"Check the loaded curve: {_f1(adv)}° at {_f0(rpm)} rpm with vacuum off. "
                                  f"{allow()} {_f0(lo)}–{_f0(hi)}° there.", published))
        if r.rpm and r.rpm > 0 and r.advance is not None and r.map_kpa is not None:
            out += self._reading_flags(r, published, owners, allow)
        if now is not None:
            idle = [w for w in self._win if now - w[0] <= IDLE_WINDOW_S]
            # the window is cleared on any gap, so an old first sample means unbroken readings
            if (idle and now - self._win[0][0] >= IDLE_WINDOW_S - 0.01
                    and all(IDLE_RPM[0] <= w[1] <= IDLE_RPM[1] for w in idle)):
                rs = [w[1] for w in idle]
                vs = [max(0.0, (self.cal.baro_kpa - w[2]) / KPA_PER_INHG) for w in idle]
                vac_swing = not self.cal.ported_vacuum and max(vs) - min(vs) > IDLE_INHG_SPREAD
                if max(rs) - min(rs) > IDLE_RPM_SPREAD or vac_swing:
                    out.append(TimingFlag("idleUnsteady", f"If the engine is idling, it's unsteady: {_f0(min(rs))}–{_f0(max(rs))} rpm, "
                                          f"{_f1(min(vs))}–{_f1(max(vs))} inHg over {_f0(IDLE_WINDOW_S)} s. Slow swings usually mean the "
                                          "mixture or carburetor balance needs setting; check for an air leak too.", owners))
            if self.hesitations and now - self.hesitations[-1][0] <= HES_SHOW_S:
                _, at, drop = self.hesitations[-1]
                out.append(TimingFlag("hesitation", f"The engine stumbled as the throttle opened at {_f0(at)} rpm: RPM fell {_f0(drop)} "
                                      "while manifold pressure rose. Usually a weak mixture on acceleration (check the oil in the SU "
                                      "dampers), sometimes too much advance at that load.", owners))
        return out

    def _reading_flags(self, r: TimingReading, published: str, owners: str, allow) -> list[TimingFlag]:
        """Checks that need a full reading: RPM, advance and pressure."""
        out: list[TimingFlag] = []
        e = self.engine
        rpm, adv, mp = r.rpm, r.advance, r.map_kpa

        if self.curve is not None:
            expected = self.curve.advance_at(rpm, mp)
            if abs(adv - expected) > OFF_CURVE_DEG:
                out.append(TimingFlag("offCurve", f"Check which curve the unit holds: it reports {_f1(adv)}°, the loaded curve gives "
                                      f"{_f1(expected)}° here. Tuning mode can also shift advance by up to 10°.",
                                      "Compared with the loaded curve"))
        elif e and (a := self.rpm_only_advance(r)) is not None and (b := e.band(rpm)) and not (b[0] <= a <= b[1]):
            out.append(TimingFlag("advanceOutsideRange", f"Check the timing with a light: {_f1(a)}° at {_f0(rpm)} rpm with almost no "
                                  f"vacuum. {allow()} {_f0(b[0])}–{_f0(b[1])}° there.", published))

        if IDLE_RPM[0] <= rpm <= IDLE_RPM[1]:
            inhg = max(0.0, (self.cal.baro_kpa - mp) / KPA_PER_INHG)
            if inhg < MIN_IDLE_VACUUM_INHG and not self.cal.ported_vacuum:
                out.append(TimingFlag("idleVacuumLow", f"If the engine is idling, check for a vacuum leak: {_f1(inhg)} inHg. Stock engines "
                                      "usually idle at 16–21 inHg; a hotter camshaft or high altitude also lowers it. If the hose is "
                                      "on a carburetor take-off, turn on Ported vacuum under Calibrate.", owners))
            if rpm < MIN_IDLE_RPM:
                out.append(TimingFlag("idleSlow", f"If the engine is idling, check the idle speed: {_f0(rpm)} rpm. "
                                      "Owners usually set 800–1000 rpm.", owners))
        return out

    def assess(self, readings: list[TimingReading]) -> "TimingAssessment | None":
        return assess(self, readings)


# -- assessment -----------------------------------------------------------------------------

STEP = 500.0            # speeds grouped in bins this wide, centered on round numbers
MIN_COUNT = 8           # two seconds at four a second: less is a gear change, not a speed
TOLERANCE = 0.5         # medians this close to the range count as inside (0.2° wire steps)


@dataclass(frozen=True)
class AssessmentRow:
    rpm: float
    count: int
    measured: float | None      # median RPM-only advance, None when too few readings
    range: Band
    change: float | None        # degrees to the middle of the range, None when within it


@dataclass(frozen=True)
class TimingAssessment:
    rows: list[AssessmentRow]
    advice: list[str]
    notes: list[str]
    used: int
    total: int
    basis: str


def _median(v: list[float]) -> float:
    s, n = sorted(v), len(v)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def _deg(v: float) -> str:
    return f"{max(1, int(_round(abs(v))))}°"


def _rpm_list(rows: list[AssessmentRow]) -> str:
    runs: list[list[float]] = []
    for r in rows:
        if runs and r.rpm - runs[-1][-1] == STEP:
            runs[-1].append(r.rpm)
        else:
            runs.append([r.rpm])
    return ", ".join(f"{int(r[0])}" if len(r) == 1 else f"{int(r[0])}–{int(r[-1])}" for r in runs) + " rpm"


def assess(c: TimingChecker, readings: list[TimingReading]) -> TimingAssessment | None:
    """Recent readings against the selected engine's range, speed by speed, with advice."""
    e = c.engine
    if e is None or (span := e.rpm_range) is None:
        return None
    centers, x = [], math.ceil(span[0] / STEP) * STEP
    while x <= span[1]:
        centers.append(x)
        x += STEP

    judged: list[tuple[float, float, float, float]] = []      # rpm, advance, lo, hi
    off_curve: list[float] = []
    for r in readings:
        a = c.rpm_only_advance(r)
        b = e.band(r.rpm) if r.rpm is not None else None
        if a is None or b is None:
            continue
        judged.append((r.rpm, a, b[0], b[1]))
        if c.curve is not None and r.advance is not None and r.map_kpa is not None:
            off_curve.append(abs(r.advance - c.curve.advance_at(r.rpm, r.map_kpa)))

    rows: list[AssessmentRow] = []
    for ctr in centers:
        band = e.band(ctr)
        if band is None:
            continue
        b = [j for j in judged if min(max(_round(j[0] / STEP) * STEP, centers[0]), centers[-1]) == ctr]
        if len(b) < MIN_COUNT:
            rows.append(AssessmentRow(ctr, len(b), None, band, None))
            continue
        a, lo, hi = _median([j[1] for j in b]), _median([j[2] for j in b]), _median([j[3] for j in b])
        outside = a < lo - TOLERANCE or a > hi + TOLERANCE
        rows.append(AssessmentRow(ctr, len(b), a, (lo, hi),
                                  _median([(j[2] + j[3]) / 2 - j[1] for j in b]) if outside else None))

    judged_rows = [r for r in rows if r.measured is not None]
    off = [r for r in rows if r.change is not None]
    advice: list[str] = []
    changes = [r.change for r in off]
    if not judged_rows:
        advice.append("Not enough readings to judge yet. Drive for a few minutes through the speeds you use, "
                      "holding each for a few seconds.")
    elif not off:
        advice.append("The advance sits within the range at every speed with enough readings. No change to the curve is suggested.")
    elif (len(off) >= 2 and len(off) == len(judged_rows) and (all(v > 0 for v in changes) or all(v < 0 for v in changes))
          and max(changes) - min(changes) <= 2):
        by = _median(changes)       # off by the same amount everywhere: one shift fixes it
        advice.append(f"{'Raise' if by > 0 else 'Lower'} the whole RPM curve by about {_deg(by)}. It sits that far "
                      f"{'below' if by > 0 else 'above'} the range at every speed checked ({int(off[0].rpm)}–{int(off[-1].rpm)} rpm).")
    else:
        for r in off:
            advice.append(f"{'Raise' if r.change > 0 else 'Lower'} the advance at {int(r.rpm)} rpm by about {_deg(r.change)}: it reads "
                          f"{_f1(r.measured)}°, and the range there is {int(_round(r.range[0]))}–{int(_round(r.range[1]))}°.")
    if off:
        advice.append("Make the change in the 123\\TUNE+ app, send the curve to the unit, then check the result with a timing light. "
                      "If the light disagrees with what this app shows, set the distributor body position instead of changing the curve.")

    notes: list[str] = []
    thin = [r for r in rows if r.measured is None]
    if thin and judged_rows:
        notes.append(f"Too few readings to judge at {_rpm_list(thin)}.")
    moving = [r for r in readings if (r.rpm or 0) > 0]
    below = sum(r.rpm < span[0] for r in moving)
    if below:
        notes.append(f"{below} readings were below {int(span[0])} rpm, where the figures start.")
    skipped = len(moving) - below - len(judged)
    if c.curve is None and skipped > 0:
        notes.append(f"{skipped} readings with the throttle part open weren't judged, because their vacuum part isn't known. "
                     "Load your .123 file to count them too.")
    if off_curve and _median(off_curve) > OFF_CURVE_DEG:
        notes.append(f"The readings differ from the loaded curve by about {_deg(_median(off_curve))}, so the unit may hold a different "
                     "curve. The vacuum part taken off each reading comes from the file, so part-throttle figures here may be off as well.")
    notes.append("Only the RPM part is judged: the reference has no vacuum figures.")
    if not e.is_verified:
        notes.append(f"The figures for {e.phrase} are unverified.")
    return TimingAssessment(rows, advice, notes, len(judged), len(readings), basis(e))
