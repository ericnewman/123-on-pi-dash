"""Owner calibrations, kept apart from the unit's raw readings. Mirrors `Calibration.swift`.

- Timing-light offset: the unit reports the advance it *commands*; a distributor body turned
  in its clamp moves where the spark fires without changing a reading. The owner reads the
  crank pulley with a strobe at a steady speed and the difference becomes an offset that is
  added wherever the advance is judged against published figures.
- Voltage trim: the unit's voltage steps are coarse (0.22 V); a multimeter reading at the
  battery gives an offset.
- Barometric pressure: with the key on and the engine stopped, manifold pressure *is* local
  air pressure, so it's captured at start-up instead of assuming sea level.
- Ported vacuum: the owner says the unit's hose is on a carburetor take-off above the throttle
  disc, which sees almost no vacuum at idle. The idle vacuum checks then don't judge vacuum.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .telemetry import BARO_KPA

BARO_RANGE = (80.0, 106.0)      # plausible air pressure, sea level to about 2000 m
BARO_HOLD_S = 2.0               # engine stopped this long with steady pressure
BARO_SPREAD_KPA = 1.5           # steadier than this, or it's not a stopped engine


@dataclass
class Calibration:
    strobe_offset_deg: float = 0.0      # crank timing = reported advance + this
    volts_offset: float = 0.0           # true volts = reported + this
    baro_kpa: float = BARO_KPA
    ported_vacuum: bool = False         # hose on a carburetor take-off: no vacuum at idle

    def volts(self, v: float | None) -> float | None:
        return None if v is None else v + self.volts_offset

    @staticmethod
    def offset(measured: float, reported: float) -> float:
        """The trim that turns `reported` into `measured`, to a tenth."""
        return round(measured - reported, 1)


@dataclass
class BaroCapture:
    """Takes local air pressure from manifold pressure while the engine is stopped,
    once per run. Returns the value from `feed` the moment it's captured."""
    _samples: list[tuple[float, float]] = field(default_factory=list)
    done: bool = False

    def feed(self, rpm: float | None, map_kpa: float | None, now: float) -> float | None:
        if self.done or map_kpa is None:
            return None
        if (rpm or 0) > 0 or not (BARO_RANGE[0] <= map_kpa <= BARO_RANGE[1]):
            self._samples.clear()
            return None
        self._samples.append((now, map_kpa))
        v = [m for _, m in self._samples]
        if max(v) - min(v) > BARO_SPREAD_KPA:
            self._samples = self._samples[-1:]
            return None
        if now - self._samples[0][0] < BARO_HOLD_S:
            return None
        self.done = True
        s = sorted(v)
        n = len(s)
        return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2
