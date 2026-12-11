"""BleSource lifecycle against a fake BLE stack: states, write sequence, reconnect,
fallback to scanning, adapter errors, and the read-only write guard."""

import asyncio
from types import SimpleNamespace

import pytest

from tune123.link import LinkState
from tune123.sources import ble
from tune123.sources.ble import (BRSP_MODE, BRSP_RX, BRSP_SERVICE, HANDSHAKE, KEEPALIVE,
                                 BleSource, ReadOnlyViolation)

ADDR = "AA:BB:CC:DD:EE:FF"
FRAME = bytes.fromhex("3030415120")


class FakeBLE:
    """Shared state for the fake client/scanner."""
    def __init__(self):
        self.clients, self.scans = [], 0
        self.unreachable: set[str] = set()
        self.adapter_error: Exception | None = None

    def scanner(self):
        outer = self

        class Scanner:
            @staticmethod
            async def find_device_by_filter(f, timeout):
                outer.scans += 1
                if outer.adapter_error:
                    raise outer.adapter_error
                dev = SimpleNamespace(address=ADDR, name="123\\TUNE+")
                assert f(dev, SimpleNamespace(service_uuids=[BRSP_SERVICE.upper()]))
                return dev
        return Scanner

    def client_factory(self, address, disconnected_callback, timeout):
        c = FakeClient(self, address, disconnected_callback)
        self.clients.append(c)
        return c


class FakeClient:
    def __init__(self, ble_, address, on_disconnect):
        self.ble, self.address, self.on_disconnect = ble_, address, on_disconnect
        self.writes: list[tuple[str, bytes, bool]] = []
        self.notify = None

    async def __aenter__(self):
        if self.ble.adapter_error:
            raise self.ble.adapter_error
        if self.address in self.ble.unreachable:
            raise TimeoutError(f"device {self.address} not found")
        return self

    async def __aexit__(self, *a):
        return False

    async def write_gatt_char(self, uuid, data, response=True):
        self.writes.append((uuid, bytes(data), response))

    async def start_notify(self, uuid, cb):
        self.notify = cb

    def push(self, data: bytes):
        self.notify(None, bytearray(data))

    def drop(self):
        self.on_disconnect(self)


async def until(pred, timeout=2.0):
    end = asyncio.get_running_loop().time() + timeout
    while not pred():
        assert asyncio.get_running_loop().time() < end, "timed out"
        await asyncio.sleep(0.005)


def make(tmp_path, fake, **kw):
    states = []
    src = BleSource(on_status=lambda s: states.append(s), state_file=tmp_path / "state.json",
                    client_factory=fake.client_factory, scanner=fake.scanner(),
                    retry_initial_s=0.01, retry_max_s=0.02, keepalive_s=0.02, **kw)
    return src, states


async def consume(src, sink):
    async for d in src.notifications():
        sink.append(d)


def test_first_connection_lifecycle(tmp_path):
    async def run():
        fake = FakeBLE()
        src, states = make(tmp_path, fake)
        got = []
        task = asyncio.create_task(consume(src, got))
        await until(lambda: fake.clients and fake.clients[0].notify)
        c = fake.clients[0]
        await until(lambda: sum(1 for w in c.writes if w[1] == KEEPALIVE) >= 2)
        c.push(FRAME)
        await until(lambda: got)
        task.cancel()
        return src, states, c, got, fake
    src, states, c, got, fake = asyncio.run(run())

    assert [s.state for s in states][:4] == [LinkState.SEARCHING, LinkState.CONNECTING,
                                             LinkState.STARTING, LinkState.LIVE]
    assert fake.scans == 1
    # exact write order: data mode, the read-only start requests, then keep-alives only
    assert c.writes[0] == (BRSP_MODE, b"\x01", True)
    rx = [w[1] for w in c.writes if w[0] == BRSP_RX]
    assert tuple(rx[:len(HANDSHAKE)]) == HANDSHAKE
    assert set(rx[len(HANDSHAKE):]) == {KEEPALIVE}
    assert got == [FRAME]
    assert (tmp_path / "state.json").read_text() == '{"address": "AA:BB:CC:DD:EE:FF"}'
    assert states[-1].lamp == "green"


def test_disconnect_retries_and_reconnects_to_remembered_unit(tmp_path):
    async def run():
        fake = FakeBLE()
        src, states = make(tmp_path, fake)
        got = []
        task = asyncio.create_task(consume(src, got))
        await until(lambda: fake.clients and fake.clients[0].notify)
        fake.clients[0].push(FRAME)
        await until(lambda: len(got) == 1)
        fake.clients[0].drop()                                 # key off / out of range
        await until(lambda: len(fake.clients) == 2 and fake.clients[1].notify)
        fake.clients[1].push(FRAME)
        await until(lambda: len(got) == 2)
        task.cancel()
        return states, fake
    states, fake = asyncio.run(run())
    seq = [s.state for s in states]
    i = seq.index(LinkState.RETRYING)
    assert states[i].detail.startswith("Lost connection to the 123") and states[i].lamp == "amber"
    assert seq[i + 1:i + 4] == [LinkState.CONNECTING, LinkState.STARTING, LinkState.LIVE]
    assert fake.scans == 1                                      # second time: no scan needed


def test_remembered_unit_not_answering_falls_back_to_scan(tmp_path):
    (tmp_path / "state.json").write_text('{"address": "11:22:33:44:55:66"}')

    async def run():
        fake = FakeBLE()
        fake.unreachable.add("11:22:33:44:55:66")
        src, states = make(tmp_path, fake)
        assert src.address == "11:22:33:44:55:66"
        task = asyncio.create_task(consume(src, []))
        await until(lambda: any(c.address == ADDR and c.notify for c in fake.clients))
        task.cancel()
        return fake, states
    fake, states = asyncio.run(run())
    assert fake.scans == 1
    assert any(s.state is LinkState.RETRYING and s.detail.startswith("123\\TUNE+ not found") for s in states)


def test_adapter_unavailable_is_reported_red(tmp_path):
    async def run():
        fake = FakeBLE()
        fake.adapter_error = RuntimeError("No Bluetooth adapters found.")
        src, states = make(tmp_path, fake)
        task = asyncio.create_task(consume(src, []))
        await until(lambda: fake.scans >= 3)                  # several retries
        task.cancel()
        return states
    states = asyncio.run(run())
    first_red = next(i for i, s in enumerate(states) if s.state is LinkState.BT_UNAVAILABLE)
    assert all(s.state is LinkState.BT_UNAVAILABLE for s in states[first_red:])   # no amber flicker
    s = states[first_red]
    assert s.lamp == "red" and s.headline == "BLUETOOTH OFF" and s.detail == "No Bluetooth adapter found"


@pytest.mark.parametrize("err,state,detail", [
    (FileNotFoundError(2, "No such file or directory"), "bt_unavailable", "Bluetooth service isn't running"),
    (RuntimeError("[org.bluez.Error.NotReady] Resource Not Ready"), "bt_unavailable", "Bluetooth adapter is off"),
    (TimeoutError(), "retrying", "123\\TUNE+ not found — ignition on?"),
    (ConnectionError("unit disconnected"), "retrying", "Lost connection to the 123"),
])
def test_errors_read_plainly(err, state, detail):
    st, d = ble.describe(err)
    assert (st.value, d) == (state, detail)


@pytest.mark.parametrize("cmd", [b"a", b"r", b"t", b"10-004\r", b"\x02", b"11@\r$"])
def test_write_guard_refuses_anything_but_read_requests(tmp_path, cmd):
    fake = FakeBLE()
    src, _ = make(tmp_path, fake)
    client = FakeClient(fake, ADDR, lambda _: None)
    with pytest.raises(ReadOnlyViolation):
        asyncio.run(src._send(client, cmd))
    assert client.writes == []


def test_allowlist_is_exactly_the_documented_reads():
    assert ble.ALLOWED_RX == {b"\r", b"10@\r", b"11@\r", b"12@\r", b"13@\r", b"v@\r", b"$"}


class ReplyingClient(FakeClient):
    """Answers each read request the way the unit does: hex text on the TX stream."""
    REPLIES = {b"10@\r": b"10 01 F4 0A\r", b"11@\r": b"31 32 33 34\r",      # 11@: security block
               b"12@\r": b"12 05 DC 1C\r", b"13@\r": b"13 00 00\r"}
    chatty = False

    async def write_gatt_char(self, uuid, data, response=True):
        await super().write_gatt_char(uuid, data, response)
        reply = self.REPLIES.get(bytes(data))
        if reply:
            self.push(reply)
            if self.chatty and data == b"11@\r":
                asyncio.get_running_loop().create_task(self._keep_talking())

    async def _keep_talking(self):
        for _ in range(40):
            await asyncio.sleep(0.02)
            self.push(b"31 ")


def _capture_source(tmp_path, fake, notes, chatty=False):
    ReplyingClient.chatty = chatty
    def factory(address, disconnected_callback, timeout):
        c = ReplyingClient(fake, address, disconnected_callback)
        fake.clients.append(c)
        return c
    return BleSource(address=ADDR, client_factory=factory, scanner=fake.scanner(), state_file=None,
                     capture_to=tmp_path, on_capture=lambda path, note: notes.append((path, note)),
                     quiet_s=0.05, reply_max_s=0.4)


def test_capture_keeps_the_curve_replies_and_never_the_pin(tmp_path):
    async def go():
        notes = []
        src = _capture_source(tmp_path, FakeBLE(), notes)
        it = src.notifications().__aiter__()
        task = asyncio.ensure_future(it.__anext__())
        await until(lambda: notes)
        task.cancel()
        return notes
    notes = asyncio.run(go())
    (path, sizes), = notes
    import json
    data = json.loads(path.read_text())
    assert set(data["replies"]) == {"10@", "12@", "13@"}
    assert bytes.fromhex("".join(data["replies"]["12@"])) == b"12 05 DC 1C\r"
    assert b"31 32 33 34" not in path.read_bytes() and "31323334" not in path.read_text()
    assert "10@" in sizes


def test_capture_gives_up_if_the_pin_reply_runs_on(tmp_path):
    async def go():
        notes = []
        src = _capture_source(tmp_path, FakeBLE(), notes, chatty=True)
        it = src.notifications().__aiter__()
        task = asyncio.ensure_future(it.__anext__())
        await until(lambda: notes)
        await asyncio.sleep(0.2)
        task.cancel()
        return notes, src
    notes, src = asyncio.run(go())
    assert notes[0][0] is None and "11@" in notes[0][1]
    assert not list(tmp_path.glob("*.json")) and src.capture_to is None


def test_found_but_refusing_twice_suggests_the_phone_app():
    async def go():
        fake = FakeBLE()
        fake.unreachable.add(ADDR)              # answers the scan, refuses the connection
        seen = []
        src = BleSource(client_factory=fake.client_factory, scanner=fake.scanner(), state_file=None,
                        on_status=seen.append, retry_initial_s=0.01, retry_max_s=0.01)
        task = asyncio.ensure_future(src.notifications().__anext__())
        await until(lambda: any(s.detail == ble.PHONE_HINT for s in seen))
        task.cancel()
        return seen
    seen = asyncio.run(go())
    retries = [s for s in seen if s.state is LinkState.RETRYING]
    assert "retry in" in retries[0].detail                      # the first failure: the usual message
    assert any(s.detail == ble.PHONE_HINT for s in retries)     # repeated: the hint


class NusServices:
    """What a newer unit lists: the Nordic UART Service and no BRSP."""
    def __init__(self, rx_props=("write-without-response", "write")):
        self.rx_props = list(rx_props)

    def get_service(self, uuid):
        return object() if uuid == ble.NUS_SERVICE else None

    def get_characteristic(self, uuid):
        return SimpleNamespace(properties=self.rx_props) if uuid == ble.NUS_RX else None


def test_a_nus_unit_gets_the_nus_start_up_and_no_brsp_mode_write(caplog):
    import logging
    caplog.set_level(logging.INFO, logger="tune123.sources.ble.raw")

    async def go():
        fake = FakeBLE()
        def factory(address, disconnected_callback, timeout):
            c = FakeClient(fake, address, disconnected_callback)
            c.services = NusServices()
            fake.clients.append(c)
            return c
        src = BleSource(address=ADDR, client_factory=factory, scanner=fake.scanner(), state_file=None)
        it = src.notifications().__aiter__()
        first = asyncio.ensure_future(it.__anext__())
        await until(lambda: fake.clients and fake.clients[0].notify)
        await until(lambda: len(fake.clients[0].writes) >= 2)
        fake.clients[0].push(FRAME)
        got = await first
        await until(lambda: len(fake.clients[0].writes) >= 3, timeout=5)   # one NUS keep-alive (1.65 s)
        first.cancel()
        return fake.clients[0].writes, got, src.status
    writes, got, status = asyncio.run(go())
    assert all(uuid == ble.NUS_RX for uuid, _, _ in writes)          # never BRSP's mode or RX
    assert [d for _, d, _ in writes][:3] == [b"$", b"\r", b"$"]
    assert got == FRAME and status.state is LinkState.LIVE
    assert any("rx 1 (5 bytes): 30 30 41 51 20" in r.getMessage() for r in caplog.records)


def test_a_device_with_neither_link_is_named_not_a_123():
    from tune123.sources.ble import describe
    state, detail = describe(ConnectionError("Not a 123\\TUNE+ (no BRSP or NUS service)"))
    assert state is LinkState.RETRYING and detail.startswith("Not a 123")
