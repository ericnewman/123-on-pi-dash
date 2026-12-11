"""Frame log format (one notification per line):  <seconds>,<hex payload>

Written by FrameLogger, replayed by ReplaySource. The same format will hold
notifications extracted from the iPhone PacketLogger capture.
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import AsyncIterator, TextIO


class FrameLogger:
    def __init__(self, fp: TextIO, clock=time.monotonic):
        self._fp, self._clock, self._t0 = fp, clock, None

    def write(self, payload: bytes) -> None:
        now = self._clock()
        self._t0 = now if self._t0 is None else self._t0
        self._fp.write(f"{now - self._t0:.3f},{payload.hex()}\n")


def read_log(path: str | Path) -> list[tuple[float, bytes]]:
    out = []
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            t, h = line.split(",", 1)
            out.append((float(t), bytes.fromhex(h)))
    return out


class ReplaySource:
    def __init__(self, path: str | Path, speed: float = 1.0, loop: bool = True):
        self.records = read_log(path)
        self.speed, self.loop = speed, loop

    async def notifications(self) -> AsyncIterator[bytes]:
        if not self.records:
            return
        while True:
            prev = 0.0
            for t, payload in self.records:
                await asyncio.sleep(max(0.0, (t - prev) / self.speed))
                prev = t
                yield payload
            if not self.loop:
                return
