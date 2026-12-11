"""Connection state shown on the dash (Pi and Mac use the same states and wording)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class LinkState(str, Enum):
    BT_UNAVAILABLE = "bt_unavailable"   # adapter off / missing / no permission
    SEARCHING = "searching"             # scanning for the unit
    CONNECTING = "connecting"
    STARTING = "starting"               # connected, sending read-only start requests
    LIVE = "live"                       # data arriving
    NO_DATA = "no_data"                 # connected, but no frames (handshake not accepted?)
    RETRYING = "retrying"               # lost / failed; waiting before the next attempt
    SIMULATED = "simulated"
    REPLAY = "replay"
    STOPPED = "stopped"
    SHUTTING_DOWN = "shutting_down"     # ignition off: powering the Pi down


# What the status lamp shows: bright green when live data is arriving, off for the simulator
# and replays, amber while working on it, red when something needs attention.
LAMP = {
    LinkState.LIVE: "green", LinkState.SIMULATED: "off", LinkState.REPLAY: "off",
    LinkState.SEARCHING: "amber", LinkState.CONNECTING: "amber",
    LinkState.STARTING: "amber", LinkState.RETRYING: "amber",
    LinkState.BT_UNAVAILABLE: "red", LinkState.NO_DATA: "red", LinkState.STOPPED: "red",
    LinkState.SHUTTING_DOWN: "amber",
}

HEADLINE = {
    LinkState.BT_UNAVAILABLE: "BLUETOOTH OFF",
    LinkState.SEARCHING: "SEARCHING",
    LinkState.CONNECTING: "CONNECTING",
    LinkState.STARTING: "STARTING",
    LinkState.LIVE: "LIVE",
    LinkState.NO_DATA: "NO DATA",
    LinkState.RETRYING: "RECONNECTING",
    LinkState.SIMULATED: "SIMULATED",
    LinkState.REPLAY: "REPLAY",
    LinkState.STOPPED: "STOPPED",
    LinkState.SHUTTING_DOWN: "KEY OFF",
}


@dataclass(frozen=True)
class LinkStatus:
    state: LinkState
    detail: str = ""

    @property
    def lamp(self) -> str:
        return LAMP[self.state]

    @property
    def headline(self) -> str:
        return HEADLINE[self.state]
