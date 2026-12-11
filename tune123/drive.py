"""What a recorded drive says about the engine: where it spent its time (the load map),
cranking and charging voltage, idle steadiness, hesitations and tuning mode.
Mirrors `DriveSummary.swift`; the "drive" cases in testdata/vectors.json hold both to it.
"""

from __future__ import annotations

from .calibration import Calibration
from .protocol import FrameError, decode, parse, split
from .telemetry import KPA_PER_INHG
from .timing import CHARGING_RPM, IDLE_RPM, MIN_CHARGING_VOLTS, TUNING_NORMAL, TimingChecker, TimingReading

RPM_STEP, RPM_TOP = 500.0, 7000.0       # load map columns
KPA_STEP, KPA_TOP = 10.0, 110.0         # load map rows
MAX_GAP_S = 1.0                         # a longer gap between records counts as this
CRANK_RPM, STARTED_RPM = 400.0, 600.0


def _pct(v: list[float], q: float) -> float:
    """Nearest-rank percentile: the value at index ⌊q·n⌋ of the sorted list."""
    s = sorted(v)
    return s[min(len(s) - 1, int(q * len(s)))]


def summarize(records: list[tuple[float, bytes]], cal: Calibration | None = None) -> dict:
    cal = cal or Calibration()
    cols, rows = int(RPM_TOP / RPM_STEP), int(KPA_TOP / KPA_STEP)
    cells = [[0.0] * cols for _ in range(rows)]     # seconds, [pressure row][rpm column]
    v: dict[str, float] = {}
    crank: list[float] = []
    running: list[float] = []
    idle_rpm: list[float] = []
    idle_inhg: list[float] = []
    started = tuning = False
    checker = TimingChecker(cal=cal)
    prev = None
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
                v[d[0]] = d[1]
        rpm, mp, volts = v.get("rpm"), v.get("map_kpa"), cal.volts(v.get("voltage_v"))
        if prev is not None and rpm and mp is not None:
            dt = min(max(0.0, t - prev), MAX_GAP_S)
            cells[min(rows - 1, int(mp // KPA_STEP))][min(cols - 1, int(rpm // RPM_STEP))] += dt
        prev = t
        if v.get("tuning_raw", 0) not in TUNING_NORMAL:
            tuning = True
        if rpm is None:
            continue
        if not started and 0 < rpm < CRANK_RPM and volts is not None:
            crank.append(volts)
        if rpm >= STARTED_RPM:
            started = True
        if rpm >= CHARGING_RPM and volts is not None:
            running.append(volts)
        if IDLE_RPM[0] <= rpm <= IDLE_RPM[1] and mp is not None:
            idle_rpm.append(rpm)
            idle_inhg.append(max(0.0, (cal.baro_kpa - mp) / KPA_PER_INHG))
        checker.observe(TimingReading(rpm=rpm, map_kpa=mp), t)

    return {
        "seconds": records[-1][0] - records[0][0] if records else 0.0,
        "load_map": {"rpm_step": RPM_STEP, "kpa_step": KPA_STEP, "cells": cells},
        "cranking_min_v": min(crank) if crank else None,
        "charging": {"median_v": _pct(running, 0.5),
                     "low_fraction": sum(x < MIN_CHARGING_VOLTS for x in running) / len(running)} if running else None,
        "idle": {"rpm": [_pct(idle_rpm, 0.1), _pct(idle_rpm, 0.9)],
                 "inhg": [_pct(idle_inhg, 0.1), _pct(idle_inhg, 0.9)]} if idle_rpm else None,
        "hesitations": [[t, rpm, drop] for t, rpm, drop in checker.hesitations],
        "tuning_seen": tuning,
    }
