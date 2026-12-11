"""Digital inputs from the car, through optocouplers, on Pi GPIO pins.

Used for night mode (panel lights) and key-off shutdown (ignition-switched feed).
Edge-triggered (gpiozero → lgpio interrupts on the Pi 5), so watching a pin costs no
CPU. Callbacks arrive on gpiozero's thread; emitting a Qt signal hands them to the GUI
thread safely.

WIRING: never connect car voltage to a GPIO pin (3.3 V max). Use an optocoupler —
see "Wire the car inputs" in docs/manual/pi/Manual.md (the ignition input is wired the same way). The pin is
pulled up, so a live car-side feed pulls it LOW (active_low=True, the default).
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QObject, Signal

log = logging.getLogger(__name__)


class GpioInput(QObject):
    changed = Signal(bool)

    def __init__(self, pin: int, name: str, active_low: bool = True, bounce_s: float = 0.1):
        super().__init__()
        from gpiozero import DigitalInputDevice      # only on the Pi
        self._dev = DigitalInputDevice(pin, pull_up=active_low, bounce_time=bounce_s)
        self._dev.when_activated = lambda: self.changed.emit(True)
        self._dev.when_deactivated = lambda: self.changed.emit(False)
        log.info("%s input on GPIO%d (%s)", name, pin, "active low" if active_low else "active high")

    @property
    def active(self) -> bool:
        return bool(self._dev.is_active)

    def close(self):
        self._dev.close()
