"""Simulated engine that emits real wire-format frames.

The engine model is pure (`Engine.step(dt)`) so tests can run it at any
speed; `SimSource` paces it in real time for the UI.
"""

from __future__ import annotations

import asyncio
import math
import random
from dataclasses import dataclass, field
from typing import AsyncIterator

from ..curve import DEFAULT, Curve
from ..protocol import FrameId, encode_value

# (duration s, target rpm, target MAP kPa, cranking)
INTRO = [
    (2.0, 0, 101, False),      # key on, engine off
    (1.2, 200, 98, True),      # cranking
    (6.0, 950, 33, False),     # fast idle
]
DRIVE = [                      # loops forever after INTRO
    (2.5, 3200, 85, False),    # pull away
    (6.0, 2600, 55, False),    # cruise
    (3.0, 4800, 97, False),    # full throttle
    (2.5, 1500, 18, False),    # overrun
    (6.0, 2300, 50, False),    # cruise
    (5.0, 850, 35, False),     # idle at a junction
]


INTRO_S = sum(seg[0] for seg in INTRO)
LAP_S = sum(seg[0] for seg in DRIVE)
# About → DEMO: one fault a lap, in turn, each tripping a live check so the CHECK lamp lights.
# A stumble as the throttle opens (DRIVE[2]), an overcharging regulator on the first cruise
# (DRIVE[1]) and a hot unit on the second (DRIVE[4]), then a clean lap.
FAULTS = ("hesitation", "supplyHigh", "unitHot", None)


def _lap(t: float) -> tuple[int, int, float] | None:
    """(lap, DRIVE segment, seconds into it) once past the intro, else None."""
    if t < INTRO_S:
        return None
    lap, t = divmod(t - INTRO_S, LAP_S)
    for i, seg in enumerate(DRIVE):
        if t < seg[0]:
            return int(lap), i, t
        t -= seg[0]
    return int(lap), len(DRIVE) - 1, 0.0


def _segment(t: float) -> tuple[float, float, bool]:
    for d, r, m, c in INTRO:
        if t < d:
            return r, m, c
        t -= d
    t %= sum(seg[0] for seg in DRIVE)
    for d, r, m, c in DRIVE:
        if t < d:
            return r, m, c
        t -= d
    return DRIVE[-1][1:]


def _lag(cur: float, target: float, tau: float, dt: float) -> float:
    return cur + (target - cur) * (1 - math.exp(-dt / tau))


@dataclass
class Engine:
    curve: Curve = DEFAULT
    seed: int = 0
    t: float = 0.0
    rpm: float = 0.0
    map_kpa: float = 101.0
    temp_c: float = 12.0
    cranking: bool = False
    faults: bool = False         # the demo's scripted faults (FAULTS)
    _rng: random.Random = field(init=False, repr=False)

    def __post_init__(self):
        self._rng = random.Random(self.seed)

    def step(self, dt: float) -> None:
        self.t += dt
        tr, tm, self.cranking = _segment(self.t)
        if self._fault() == "hesitation" and 0.3 <= self._pos[2] < 1.2:
            tr = 2200.0              # RPM sags under the opening throttle
        self.rpm = max(0.0, _lag(self.rpm, tr, 0.35 if tr > self.rpm else 0.6, dt))
        self.map_kpa = _lag(self.map_kpa, tm, 0.15, dt)
        if self.rpm > 300:
            self.temp_c = _lag(self.temp_c, 85.0, 240.0, dt)

    @property
    def _pos(self) -> tuple[int, int, float]:
        return _lap(self.t) or (0, -1, 0.0)

    def _fault(self) -> str | None:
        """The scripted fault active now, if any."""
        if not self.faults or _lap(self.t) is None:
            return None
        lap, seg, _ = self._pos
        kind = FAULTS[lap % len(FAULTS)]
        return kind if seg == {"hesitation": 2, "supplyHigh": 1, "unitHot": 4}.get(kind) else None

    def readings(self) -> dict[FrameId, float]:
        running = self.rpm > 300
        g = self._rng.gauss
        rpm = self.rpm + (g(0, 12) if running else 0.0)
        volts = 10.2 if self.cranking else (14.1 if running else 12.5)
        # coil current: saturated dwell, sagging a little at high rpm
        amps = 0.0 if self.rpm < 50 else max(0.0, 3.6 - self.rpm / 4000)
        fault = self._fault()
        if fault == "supplyHigh":
            volts = 15.6
        return {
            FrameId.RPM: rpm,
            FrameId.ADVANCE: self.curve.advance_at(rpm, self.map_kpa) if running else 0.0,
            FrameId.MAP: self.map_kpa + g(0, 0.6),
            FrameId.TEMPERATURE: 98.0 if fault == "unitHot" else self.temp_c,
            FrameId.CURRENT: amps,
            FrameId.VOLTAGE: volts + g(0, 0.05),
            FrameId.TUNING: 0,
        }


class SimSource:
    """One frame per notification, round-robin across fields (as the unit does)."""

    ORDER = [f for f in FrameId if f is not FrameId.UNKNOWN_42]

    def __init__(self, engine: Engine | None = None, frame_interval: float = 0.02):
        self.engine = engine or Engine()
        self.interval = frame_interval
        self._i = 0

    def frames(self, n: int) -> list[bytes]:
        """Advance the engine and return the next n notifications (no sleeping)."""
        out = []
        for _ in range(n):
            self.engine.step(self.interval)
            fid = self.ORDER[self._i % len(self.ORDER)]
            self._i += 1
            out.append(encode_value(fid, self.engine.readings()[fid]).encode())
        return out

    async def notifications(self) -> AsyncIterator[bytes]:
        while True:
            yield self.frames(1)[0]
            await asyncio.sleep(self.interval)
