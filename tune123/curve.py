"""Ignition curves in the 123\\TUNE `.123` XML format.

The 123 computes advance as: RPM-curve(rpm) + vacuum-curve(map_kpa), the
vacuum part only above StartMAP rpm. Both curves are linear interpolations
between points, flat outside the end points.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path


def _interp(points: list[tuple[float, float]], x: float) -> float:
    xs = [p[0] for p in points]
    i = bisect_right(xs, x)
    if i == 0:
        return points[0][1]
    if i == len(points):
        return points[-1][1]
    (x0, y0), (x1, y1) = points[i - 1], points[i]
    return y0 if x1 == x0 else y0 + (x - x0) * (y1 - y0) / (x1 - x0)


@dataclass(frozen=True)
class Curve:
    advance: list[tuple[float, float]]   # (rpm, degrees)
    vacuum: list[tuple[float, float]]    # (kPa absolute, degrees)
    vacuum_start_rpm: float
    max_rpm: float

    def advance_at(self, rpm: float, map_kpa: float) -> float:
        adv = _interp(self.advance, rpm)
        if self.vacuum and rpm >= self.vacuum_start_rpm:
            adv += _interp(self.vacuum, map_kpa)
        return adv

    @classmethod
    def load(cls, path: str | Path) -> "Curve":
        return cls.from_xml(ET.parse(path).getroot())

    @classmethod
    def from_xml(cls, root) -> "Curve":
        """From an already-parsed `.123` document, for callers that also read its Description."""
        ac, vc = root.find("IgnitionCurves/AdvanceCurve"), root.find("IgnitionCurves/VacuumCurve")
        adv = sorted((float(p.findtext("RPM")), float(p.findtext("AdvanceDegrees")))
                     for p in ac.findall("AdvancePoint"))
        vac = sorted((float(p.findtext("kP")), float(p.findtext("VacuumDegrees")))
                     for p in vc.findall("VacuumPoint")) if vc is not None else []
        start = float(vc.findtext("StartMAP", "0")) if vc is not None else 0.0
        return cls(adv, vac, start, float(ac.findtext("MaxRPM", "6000")))


# Plausible MGB 18V-type curve for simulation only — not anyone's real tune.
DEFAULT = Curve(
    advance=[(500, 10), (800, 10), (1200, 14), (2000, 22), (3000, 28), (4500, 32), (8000, 32)],
    vacuum=[(0, 12), (35, 12), (60, 6), (80, 0), (100, 0)],
    vacuum_start_rpm=1200,
    max_rpm=6000,
)
