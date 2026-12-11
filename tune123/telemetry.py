"""Latest decoded values plus per-field freshness."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from .protocol import FrameError, decode, parse, split

FIELDS = ("rpm", "advance_deg", "map_kpa", "temp_c", "current_a", "voltage_v", "tuning_raw")
BARO_KPA = 101.3            # sea-level default; good enough for a vacuum gauge
KPA_PER_INHG = 3.38639


@dataclass
class Telemetry:
    values: dict[str, float] = field(default_factory=dict)
    updated: dict[str, float] = field(default_factory=dict)
    frames_ok: int = 0
    frames_bad: int = 0
    clock: callable = time.monotonic
    baro_kpa: float = BARO_KPA          # local air pressure, once measured (see calibration.py)

    def feed(self, payload: bytes) -> list[str]:
        """Apply one notification; return names of fields that changed."""
        changed = []
        try:
            frames = list(split(payload))
        except FrameError:
            self.frames_bad += 1
            return changed
        now = self.clock()
        for raw in frames:
            try:
                decoded = decode(parse(raw))
            except FrameError:
                self.frames_bad += 1
                continue
            self.frames_ok += 1
            if decoded is None:
                continue
            name, value = decoded
            self.updated[name] = now
            if self.values.get(name) != value:
                self.values[name] = value
                changed.append(name)
        return changed

    def age(self, name: str) -> float:
        t = self.updated.get(name)
        return float("inf") if t is None else self.clock() - t

    @property
    def vacuum_inhg(self) -> float | None:
        m = self.values.get("map_kpa")
        return None if m is None else max(0.0, (self.baro_kpa - m) / KPA_PER_INHG)
