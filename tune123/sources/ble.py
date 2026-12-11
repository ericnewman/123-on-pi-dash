"""Live 123\\TUNE+ over BLE — read-only, with a visible connection lifecycle.

Transport: the unit's radio is a BlueRadios module speaking BRSP (serial over BLE).
Bring-up: write 0x01 to MODE (data mode), subscribe to TX, then send the same
read-only requests the official app sends. Per the iafilius simulator these are
`\\r`, `10@`…`13@` (curve/config reads) and `v@` (version), followed by `$` keep-alives.

Security: the dash never asks for, sends or stores a PIN. The `11@` reply holds the
unit's security settings, which the dash has no use for: FrameStream discards it
unread and it's never logged.

Safety: every write to RX goes through `_send`, which refuses anything outside
ALLOWED_RX. Single-byte commands (tuning +/−/toggle) and curve writes can change the
ignition timing and must never be sent from the dash.

UNVERIFIED until the iPhone capture: the exact start sequence and keep-alive interval.
"""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import AsyncIterator, Callable

from ..link import LinkState, LinkStatus

log = logging.getLogger(__name__)

DEVICE_NAME = "123\\TUNE+"
BRSP_SERVICE = "da2b84f1-6279-48de-bdc0-afbea0226079"
BRSP_MODE = "a87988b9-694c-479c-900e-95dfa6c00a24"
BRSP_RX = "bf03260c-7205-4c25-af43-93b1c299d159"   # client -> unit
BRSP_TX = "18cda784-4bd3-4370-85bb-bfed91ec86af"   # unit -> client (notify)
BRSP_MODE_DATA = b"\x01"

HANDSHAKE: tuple[bytes, ...] = (b"\r", b"10@\r", b"11@\r", b"12@\r", b"13@\r", b"v@\r")
KEEPALIVE = b"$"

# Newer units carry the same serial link over the Nordic UART Service instead of BRSP: Eric's
# unit lists only NUS (seen in BlueZ's service cache, 2026-11-16). Per the published notes for
# NUS units (niedi74/waveshare-vdo-clock): no mode write; subscribe, "$", ~120 ms, CR, then "$"
# every ~1.65 s. Both writes are already on the read-only allowlist. Frame layout over NUS is
# unconfirmed: raw notifications are logged (logger "tune123.sources.ble.raw") to settle it.
NUS_SERVICE = "6e400001-b5a3-f393-e0a9-e50e24dcca9e"
NUS_RX = "6e400002-b5a3-f393-e0a9-e50e24dcca9e"     # client -> unit
NUS_TX = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"     # unit -> client (notify)
NUS_HANDSHAKE: tuple[bytes, ...] = (b"$", b"\r")
NUS_PAUSE_S, NUS_KEEPALIVE_S = 0.12, 1.65
RAW_LOG_FIRST = 300          # raw notifications logged per connection
raw_log = logging.getLogger(__name__ + ".raw")
ALLOWED_RX = frozenset(HANDSHAKE) | frozenset(NUS_HANDSHAKE) | {KEEPALIVE}

STATE_FILE = Path.home() / ".config" / "123dash" / "state.json"
CAPTURES = Path.home() / "123 Captures"
# Replies kept by a capture: the curve and configuration reads. Never 11@: its reply holds security settings.
CAPTURED = (b"10@\r", b"12@\r", b"13@\r")
QUIET_S, REPLY_MAX_S = 0.4, 3.0
# Found the unit but couldn't join it this many times running: almost always a phone holding it
PHONE_HINT_AFTER = 2
PHONE_HINT = "Found the 123\\TUNE+, but it won't connect. If its app is open on a phone, close it."      # a reply is over after this long without data; give up after this


class ReadOnlyViolation(RuntimeError):
    pass


def describe(e: BaseException) -> tuple[LinkState, str]:
    """Turn a BLE failure into what the driver should read on the dash."""
    s = str(e).lower()
    if isinstance(e, FileNotFoundError) or "dbus" in s or "org.freedesktop.dbus" in s:
        return LinkState.BT_UNAVAILABLE, "Bluetooth service isn't running"
    if "no bluetooth adapter" in s:
        return LinkState.BT_UNAVAILABLE, "No Bluetooth adapter found"
    if any(k in s for k in ("notready", "not ready", "powered off", "notavailable")):
        return LinkState.BT_UNAVAILABLE, "Bluetooth adapter is off"
    if "permission" in s or "not authorized" in s:
        return LinkState.BT_UNAVAILABLE, "No permission to use Bluetooth"
    if isinstance(e, TimeoutError) or "not found" in s:
        return LinkState.RETRYING, "123\\TUNE+ not found — ignition on?"
    if "no brsp or nus service" in s:
        return LinkState.RETRYING, "Not a 123\\TUNE+ (no BRSP or NUS service)"
    if "disconnected" in s or isinstance(e, ConnectionError):
        return LinkState.RETRYING, "Lost connection to the 123"
    return LinkState.RETRYING, _reason(e)


class BleSource:
    def __init__(self, address: str | None = None,
                 on_status: Callable[[LinkStatus], None] | None = None,
                 state_file: Path | None = STATE_FILE,
                 client_factory=None, scanner=None,
                 retry_initial_s: float = 0.5, retry_max_s: float = 2.0,
                 keepalive_s: float = 1.0, scan_timeout_s: float = 8.0, direct_timeout_s: float = 20.0,
                 capture_to: Path | None = None, on_capture: Callable[[Path | None, str], None] | None = None,
                 quiet_s: float = QUIET_S, reply_max_s: float = REPLY_MAX_S):
        if client_factory is None or scanner is None:
            from bleak import BleakClient, BleakScanner
            client_factory = client_factory or BleakClient
            scanner = scanner or BleakScanner
        self._client_factory, self._scanner = client_factory, scanner
        self._on_status = on_status or (lambda s: None)
        self._state_file = state_file
        self.address = address or self._remembered()
        self.retry_initial_s, self.retry_max_s = retry_initial_s, retry_max_s
        self.keepalive_s, self.scan_timeout_s, self.direct_timeout_s = keepalive_s, scan_timeout_s, direct_timeout_s
        self.status = LinkStatus(LinkState.SEARCHING)
        self.connected = False
        self._join_failures = 0              # found the unit, didn't get to live data
        # One capture of the start-up replies at the next connection, to work out how the unit
        # sends its stored curve. Off unless asked for; it only adds pauses, never a new request.
        self.capture_to, self._on_capture = capture_to, on_capture or (lambda path, note: None)
        self.quiet_s, self.reply_max_s = quiet_s, reply_max_s

    # -- status / persistence ------------------------------------------------

    def _set(self, state: LinkState, detail: str = "") -> None:
        s = LinkStatus(state, detail)
        if s != self.status:
            self.status = s
            log.info("link: %s %s", state.value, detail)
            self._on_status(s)

    def _remembered(self) -> str | None:
        try:
            return json.loads(self._state_file.read_text()).get("address") if self._state_file else None
        except (OSError, ValueError):
            return None

    def _remember(self, address: str) -> None:
        if not self._state_file or address == self._remembered():
            return
        try:
            self._state_file.parent.mkdir(parents=True, exist_ok=True)
            self._state_file.write_text(json.dumps({"address": address}))
        except OSError as e:
            log.warning("could not remember address: %s", e)

    async def _nus(self, c, on_data, step) -> None:
        """The NUS variant: no mode write, a short start-up, and its own keep-alive pace."""
        if self.capture_to is not None:          # the capture reads BRSP's start-up replies
            self.capture_to = None
            self._on_capture(None, "Capture isn't available yet for this unit: it uses the newer NUS link")
        await c.start_notify(NUS_TX, on_data)
        step("subscribed to NUS TX")
        self._set(LinkState.STARTING, "Requesting live data")
        response = nus_write_with_response(c)
        step(f"NUS writes {'with' if response else 'without'} response")
        for i, msg in enumerate(NUS_HANDSHAKE):
            if i:
                await asyncio.sleep(NUS_PAUSE_S)
            await self._send(c, msg, response=response, rx=NUS_RX)
            step(f"sent {msg.decode().strip() or 'CR'}")
        self.connected = True
        self.address = c.address if getattr(c, "address", None) else self.address
        if self.address:
            self._remember(self.address)
        try:
            while True:
                await asyncio.sleep(NUS_KEEPALIVE_S)
                await self._send(c, KEEPALIVE, response=response, rx=NUS_RX)
        finally:
            self.connected = False

    # -- capture ------------------------------------------------------------

    async def _quiet(self, last: list[float]) -> bool:
        """Waits until no data has arrived for `quiet_s`; False if the unit keeps talking."""
        loop = asyncio.get_running_loop()
        start = loop.time()
        last[0] = max(last[0], start)
        while loop.time() - last[0] < self.quiet_s:
            if loop.time() - start > self.reply_max_s:
                return False
            await asyncio.sleep(0.05)
        return True

    def _write_capture(self, address: str, replies: dict[str, list[bytes]]) -> None:
        from datetime import datetime
        folder, self.capture_to = self.capture_to, None          # one capture per request
        try:
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / datetime.now().strftime("curve-%Y-%m-%dT%H-%M-%S.json")
            path.write_text(json.dumps({
                "about": "Replies from a 123\\TUNE+ to the read requests 10@, 12@ and 13@ at connection, "
                         "captured by 123 On Pi to work out how the unit sends its stored curve. "
                         "The 11@ reply holds security settings and is never kept.",
                "unit": address,
                "replies": {k: [d.hex() for d in v] for k, v in replies.items()},
            }, indent=1))
            sizes = ", ".join(f"{k} {sum(len(d) for d in v)} bytes" for k, v in replies.items())
            log.info("captured curve replies to %s (%s)", path, sizes)
            self._on_capture(path, sizes)
        except OSError as e:
            log.warning("couldn't save the capture: %s", e)
            self._on_capture(None, f"Couldn't save the capture: {e}")

    # -- writes (the only path to RX) ---------------------------------------

    async def _send(self, client, data: bytes, response: bool = True, rx: str = BRSP_RX) -> None:
        if data not in ALLOWED_RX:
            raise ReadOnlyViolation(f"refusing to write {data!r} to the 123 (not a read-only request)")
        await client.write_gatt_char(rx, data, response=response)

    # -- lifecycle -------------------------------------------------------------

    async def _find(self) -> str:
        if self.status.state is not LinkState.BT_UNAVAILABLE:   # stay red until Bluetooth recovers
            self._set(LinkState.SEARCHING, "Looking for the 123\\TUNE+ — ignition on?")
        seen = {}

        def match(d, ad):
            svcs = [u.lower() for u in (ad.service_uuids or [])]
            ok = BRSP_SERVICE in svcs or d.name == DEVICE_NAME or (NUS_SERVICE in svcs and "123" in (d.name or ""))
            if ok:
                seen[d.address] = (d.name, getattr(ad, "rssi", None))
            return ok

        t0 = asyncio.get_running_loop().time()
        dev = await self._scanner.find_device_by_filter(match, timeout=self.scan_timeout_s)
        took = asyncio.get_running_loop().time() - t0
        if dev is None:
            log.info("scan: no 123\\TUNE+ in %.1f s", took)
            raise TimeoutError("123\\TUNE+ not found")
        name, rssi = seen.get(dev.address, (dev.name, None))
        log.info("scan: found %s (%s) in %.1f s, signal %s dBm", dev.address, name, took, rssi)
        return dev.address

    async def _session(self, address: str, queue: asyncio.Queue) -> None:
        """Connect, start the data stream and pump notifications into `queue`."""
        self._set(LinkState.CONNECTING, address)

        def on_disconnect(_client):
            queue.put_nowait(ConnectionError("unit disconnected"))

        capture = self.capture_to is not None
        bucket: list[bytes] | None = None      # where replies go while capturing; None drops them
        last = [0.0]

        seen = [0]

        def on_data(_, d):
            last[0] = asyncio.get_running_loop().time()
            if seen[0] < RAW_LOG_FIRST:
                seen[0] += 1
                raw_log.info("rx %d (%d bytes): %s  %r", seen[0], len(d), bytes(d).hex(" "), bytes(d))
            if bucket is not None:
                bucket.append(bytes(d))
            queue.put_nowait(bytes(d))

        loop = asyncio.get_running_loop()
        t0 = loop.time()
        step = lambda what: log.info("connect %s: %s at %.2f s", address, what, loop.time() - t0)  # noqa: E731
        step(f"opening (limit {self.direct_timeout_s:g} s)")
        async with self._client_factory(address, disconnected_callback=on_disconnect,
                                        timeout=self.direct_timeout_s) as c:
            step("connected, services found")
            profile = link_profile(c)
            step(f"profile {profile}")
            if profile == "nus":
                await self._nus(c, on_data, step)
                return
            await c.write_gatt_char(BRSP_MODE, BRSP_MODE_DATA, response=True)
            step("BRSP data mode set")
            await c.start_notify(BRSP_TX, on_data)
            step("subscribed to TX")
            self._set(LinkState.STARTING, "Reading the unit's curve data" if capture else "Requesting live data")
            replies: dict[str, list[bytes]] = {}
            for msg in HANDSHAKE:
                if capture:
                    bucket = replies.setdefault(msg.decode().strip(), []) if msg in CAPTURED else None
                await self._send(c, msg)
                step(f"sent {msg.decode().strip() or 'CR'}")
                if capture and msg != HANDSHAKE[-1] and not await self._quiet(last):
                    # still talking: the next reply could carry the end of this one (after 11@, security settings)
                    bucket, capture = None, False
                    self.capture_to = None
                    self._on_capture(None, f"Capture stopped: the unit didn't finish its reply to {msg.decode().strip()}")
            bucket = None
            if capture:
                self._write_capture(address, replies)
            self.connected = True
            self.address = address            # reconnect directly next time (no scan)
            self._remember(address)
            try:
                while True:
                    await asyncio.sleep(self.keepalive_s)
                    await self._send(c, KEEPALIVE, response=False)
            finally:
                self.connected = False

    async def notifications(self) -> AsyncIterator[bytes]:
        backoff = self.retry_initial_s
        while True:
            queue: asyncio.Queue = asyncio.Queue()
            session = None
            try:
                address = self.address
                if address is None:
                    address = await self._find()
                session = asyncio.create_task(self._session(address, queue))
                session.add_done_callback(
                    lambda t: queue.put_nowait(t.exception() or ConnectionError("session ended"))
                    if not t.cancelled() else None)
                while True:
                    item = await queue.get()
                    if isinstance(item, BaseException):
                        raise item
                    if self.status.state is not LinkState.LIVE:
                        log.info("live: first data from %s", address)
                        self._set(LinkState.LIVE, "")
                        self._join_failures = 0
                    backoff = self.retry_initial_s
                    yield item
            except ReadOnlyViolation:
                raise                                     # a bug, never retry around it
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001 — any BLE failure means retry
                was = self.status.state
                state, detail = describe(e)
                if state is LinkState.RETRYING and was in (LinkState.CONNECTING, LinkState.STARTING):
                    # the unit answered the scan but wouldn't take us: it takes one client at a time
                    self._join_failures += 1
                if state is LinkState.RETRYING:
                    if isinstance(e, TimeoutError) and self.address and was is LinkState.CONNECTING:
                        self.address = None              # remembered unit not answering: scan next time
                    detail = PHONE_HINT if self._join_failures >= PHONE_HINT_AFTER else detail + f" · retry in {backoff:g} s"
                log.info("link failure while %s: %r", was.value, e, exc_info=was is not LinkState.SEARCHING)
                self._set(state, detail)
            finally:
                self.connected = False
                if session and not session.done():
                    session.cancel()
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, self.retry_max_s)


def link_profile(client) -> str:
    """Which serial link the connected unit offers: "brsp" (older units) or "nus" (newer)."""
    services = getattr(client, "services", None)
    if services is None:                     # a client that can't list services: the original link
        return "brsp"
    if services.get_service(BRSP_SERVICE) is not None:
        return "brsp"
    if services.get_service(NUS_SERVICE) is not None:
        return "nus"
    raise ConnectionError("Not a 123\\TUNE+ (no BRSP or NUS service)")


def nus_write_with_response(client) -> bool:
    """Write with response if NUS's RX takes it; otherwise without (many NUS devices only offer that)."""
    try:
        props = client.services.get_characteristic(NUS_RX).properties
    except Exception:  # noqa: BLE001
        return True
    return "write" in props


def _reason(e: Exception) -> str:
    s = str(e) or type(e).__name__
    return s if len(s) <= 60 else s[:57] + "…"
