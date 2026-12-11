"""Key-off shutdown: when the ignition feed drops and stays off, power the Pi down cleanly.

The Pi must be kept alive after key-off by a hold-up supply (UPS HAT or supercap) for
long enough to finish shutting down (~10 s on a Pi 5 with a read-only root). If the key
comes back during the countdown (e.g. a quick restart), the shutdown is cancelled.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Awaitable, Callable

log = logging.getLogger(__name__)


class KeyOffMonitor:
    def __init__(self, shutdown: Callable[[], Awaitable[None] | None],
                 on_countdown: Callable[[int | None], None] = lambda s: None,
                 delay_s: int = 5, tick_s: float = 1.0):
        """`shutdown` is called once the ignition has been off for `delay_s` seconds.
        `on_countdown(n)` reports seconds remaining each second; None when cancelled."""
        self._shutdown, self._on_countdown, self.delay_s = shutdown, on_countdown, delay_s
        self._tick = tick_s
        self._task: asyncio.Task | None = None
        self.fired = False

    def ignition(self, on: bool) -> None:
        if on:
            if self._task and not self._task.done():
                self._task.cancel()
                log.info("ignition back on: shutdown cancelled")
                self._on_countdown(None)
            self._task = None
        elif self._task is None and not self.fired:
            self._task = asyncio.get_running_loop().create_task(self._count())

    async def _count(self):
        for left in range(self.delay_s, 0, -1):
            self._on_countdown(left)
            await asyncio.sleep(self._tick)
        self.fired = True
        self._on_countdown(0)
        log.warning("ignition off for %d s: shutting down", self.delay_s)
        r = self._shutdown()
        if asyncio.iscoroutine(r):
            await r
