"""Import an Apple PacketLogger (.pklg) capture of the 123\\TUNE+ iPhone app.

    python -m tune123.pklg capture.pklg -o drive.log

Produces a frame log (replayable by every source/viewer) and prints every
ATT write the phone sent — that sequence is the connect handshake.

Layers: pklg record -> HCI ACL (types 0x02 sent, 0x03 received) -> L2CAP
(CID 0x0004 = ATT) -> ATT PDU. Records are [len u32][ts u64][type u8][data];
byte order is big-endian in older files and little-endian in newer ones, so
it is detected from the first record.
"""

from __future__ import annotations

import argparse
import struct
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from .protocol import FrameError, parse, split

ACL_SENT, ACL_RECV = 0x02, 0x03
CID_ATT = 0x0004
ATT_READ_BY_TYPE_RSP = 0x09
ATT_WRITE_REQ, ATT_WRITE_CMD = 0x12, 0x52
ATT_NOTIFY, ATT_INDICATE = 0x1B, 0x1D

KNOWN_UUIDS = {
    "99564a02-dc01-4d3c-b04e-3bb1ef0571b2": "BRSP Info",
    "a87988b9-694c-479c-900e-95dfa6c00a24": "BRSP Mode",
    "bf03260c-7205-4c25-af43-93b1c299d159": "BRSP RX",
    "18cda784-4bd3-4370-85bb-bfed91ec86af": "BRSP TX",
    "2902": "CCCD (notify on/off)",
}


@dataclass(frozen=True)
class AttEvent:
    t: float            # seconds since capture start
    sent: bool          # True = phone -> unit
    opcode: int
    handle: int
    value: bytes


@dataclass
class Capture:
    events: list[AttEvent] = field(default_factory=list)
    handle_uuids: dict[int, str] = field(default_factory=dict)

    def name(self, handle: int) -> str:
        u = self.handle_uuids.get(handle)
        return f"0x{handle:04X}" + (f" {KNOWN_UUIDS.get(u, u)}" if u else "")

    @property
    def writes(self) -> list[AttEvent]:
        return [e for e in self.events if e.sent and e.opcode in (ATT_WRITE_REQ, ATT_WRITE_CMD)]

    def data_notifications(self) -> list[AttEvent]:
        """Notifications on the handle that carries valid 123 frames."""
        def valid(v: bytes) -> bool:
            try:
                return all(parse(f) for f in split(v))
            except FrameError:
                return False
        notes = [e for e in self.events if not e.sent and e.opcode in (ATT_NOTIFY, ATT_INDICATE)]
        counts = Counter(e.handle for e in notes if valid(e.value))
        if not counts:
            return []
        h = counts.most_common(1)[0][0]
        return [e for e in notes if e.handle == h and valid(e.value)]


def _records(data: bytes):
    if len(data) < 4:
        return
    be = struct.unpack(">I", data[:4])[0]
    order = ">" if 9 <= be <= len(data) - 4 else "<"
    i = 0
    while i + 13 <= len(data):
        (n,) = struct.unpack(order + "I", data[i:i + 4])
        if n < 9 or i + 4 + n > len(data):
            break
        (ts,) = struct.unpack(order + "Q", data[i + 4:i + 12])
        yield (ts >> 32) + (ts & 0xFFFFFFFF) / 1e6, data[i + 12], data[i + 13:i + 4 + n]
        i += 4 + n


def _uuid(raw: bytes) -> str:
    if len(raw) == 2:
        return f"{int.from_bytes(raw, 'little'):04x}"
    h = raw[::-1].hex()
    return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:]}"


def load(path: str | Path) -> Capture:
    cap = Capture()
    pending: dict[tuple[bool, int], bytearray] = {}
    need: dict[tuple[bool, int], int] = defaultdict(int)
    t0 = None
    for ts, rtype, pkt in _records(Path(path).read_bytes()):
        if rtype not in (ACL_SENT, ACL_RECV) or len(pkt) < 4:
            continue
        t0 = ts if t0 is None else t0
        hf, _ = struct.unpack("<HH", pkt[:4])
        conn, pb, payload = hf & 0x0FFF, (hf >> 12) & 0x3, pkt[4:]
        key = (rtype == ACL_SENT, conn)
        if pb == 0x1:                       # continuation fragment
            if key not in pending:
                continue
            pending[key] += payload
        else:                               # start of L2CAP PDU
            if len(payload) < 4:
                continue
            pending[key] = bytearray(payload)
            need[key] = struct.unpack("<H", payload[:2])[0] + 4
        if len(pending[key]) < need[key]:
            continue
        l2 = bytes(pending.pop(key))
        cid = struct.unpack("<H", l2[2:4])[0]
        if cid != CID_ATT or len(l2) < 5:
            continue
        att = l2[4:need[key]]
        op = att[0]
        if op == ATT_READ_BY_TYPE_RSP and len(att) > 2:
            n = att[1]
            for j in range(2, len(att) - n + 1, n):
                e = att[j:j + n]
                if n in (7, 21):            # characteristic declaration
                    cap.handle_uuids[struct.unpack("<H", e[3:5])[0]] = _uuid(e[5:])
        elif op in (ATT_WRITE_REQ, ATT_WRITE_CMD, ATT_NOTIFY, ATT_INDICATE) and len(att) >= 3:
            handle = struct.unpack("<H", att[1:3])[0]
            cap.events.append(AttEvent(ts - t0, key[0], op, handle, att[3:]))
    # CCCD handles are not declared characteristics; label by convention (char handle + 1).
    for h, u in list(cap.handle_uuids.items()):
        if u in KNOWN_UUIDS and h + 1 not in cap.handle_uuids:
            cap.handle_uuids.setdefault(h + 1, "2902")
    return cap


def _show(v: bytes) -> str:
    text = "".join(chr(b) if 32 <= b < 127 else "." for b in v)
    return f"{v.hex(' ')}  |{text}|"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("capture")
    p.add_argument("-o", "--out", help="write frame log here")
    a = p.parse_args(argv)
    cap = load(a.capture)

    print(f"Writes from phone ({len(cap.writes)}):")
    for e in cap.writes:
        kind = "req" if e.opcode == ATT_WRITE_REQ else "cmd"
        print(f"  {e.t:9.3f}s  {kind}  {cap.name(e.handle):32}  {_show(e.value)}")

    data = cap.data_notifications()
    print(f"\nData notifications: {len(data)}"
          + (f" on {cap.name(data[0].handle)}" if data else " (none found)"))
    if data and a.out:
        t0 = data[0].t
        with open(a.out, "w") as f:
            f.write(f"# imported from {Path(a.capture).name}\n")
            for e in data:
                f.write(f"{e.t - t0:.3f},{e.value.hex()}\n")
        print(f"Wrote {a.out}")


if __name__ == "__main__":
    main()
