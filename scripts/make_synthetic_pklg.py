"""Build testdata/synthetic.pklg (+ .expected.json) for both test suites.

Mimics what the iPhone should log: service discovery, BRSP Mode write,
CCCD enable, a placeholder 'PIN' write on RX, then live notifications —
plus noise the importer must ignore (HCI events, non-ATT CIDs, other
handles) and one notification split across two ACL fragments.

    python scripts/make_synthetic_pklg.py [--little-endian]
"""

from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tune123.sources.sim import SimSource  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "testdata"
CONN = 0x0040
H_INFO, H_MODE, H_RX, H_TX = 0x0012, 0x0015, 0x0018, 0x001B
UUIDS = {
    H_INFO: "99564a02-dc01-4d3c-b04e-3bb1ef0571b2",
    H_MODE: "a87988b9-694c-479c-900e-95dfa6c00a24",
    H_RX: "bf03260c-7205-4c25-af43-93b1c299d159",
    H_TX: "18cda784-4bd3-4370-85bb-bfed91ec86af",
}


def uuid_le(u: str) -> bytes:
    return bytes.fromhex(u.replace("-", ""))[::-1]


def acl(att: bytes, cid: int = 4) -> bytes:
    l2 = struct.pack("<HH", len(att), cid) + att
    return struct.pack("<HH", CONN | (0x2 << 12), len(l2)) + l2


def build(order: str) -> tuple[bytes, dict]:
    recs: list[tuple[float, int, bytes]] = []
    t = 1_700_000_000.0

    def rec(dt: float, rtype: int, pkt: bytes):
        nonlocal t
        t += dt
        recs.append((t, rtype, pkt))

    rec(0, 0x01, b"\x0e\x04\x01\x03\x0c\x00")                 # HCI event noise
    entries = b"".join(struct.pack("<HBH", h - 1, 0x1A, h) + uuid_le(u) for h, u in UUIDS.items())
    rec(0.05, 0x03, acl(bytes([0x09, 21]) + entries))           # Read By Type rsp
    writes = [
        (0x12, H_MODE, b"\x01"),
        (0x12, H_TX + 1, b"\x01\x00"),                          # CCCD notify on
        (0x52, H_RX, b"PIN?"),                                  # placeholder handshake
    ]
    for op, h, v in writes:
        rec(0.1, 0x02, acl(struct.pack("<BH", op, h) + v))
    rec(0.01, 0x02, acl(b"\x02\x00\x02", cid=5))                # signalling channel noise

    frames = SimSource().frames(40)
    first_t = None
    for i, f in enumerate(frames):
        pkt = acl(struct.pack("<BH", 0x1B, H_TX) + f)
        if i == 7:                                              # split across fragments
            rec(0.02, 0x03, pkt[:4 + 6])
            hf = struct.pack("<HH", CONN | (0x1 << 12), len(pkt) - 10)
            rec(0.0, 0x03, hf + pkt[10:])
            # fix first fragment's ACL length
            first = recs[-2]
            recs[-2] = (first[0], first[1], first[2][:2] + struct.pack("<H", 6) + first[2][4:])
        else:
            rec(0.02, 0x03, pkt)
        first_t = recs[-1][0] if first_t is None else first_t
        if i == 20:
            rec(0.001, 0x03, acl(struct.pack("<BH", 0x1B, 0x0030) + b"\x64"))  # battery noise

    blob = b""
    for ts, rtype, pkt in recs:
        secs, usecs = int(ts), round((ts % 1) * 1e6)
        body = struct.pack(order + "Q", (secs << 32) | usecs) + bytes([rtype]) + pkt
        blob += struct.pack(order + "I", len(body)) + body

    expected = {
        "writes": [{"opcode": op, "handle": h, "hex": v.hex()} for op, h, v in writes],
        "data_handle": H_TX,
        "data_frames": [f.hex() for f in frames],
        "handle_uuids": {str(h): u for h, u in UUIDS.items()},
    }
    return blob, expected


if __name__ == "__main__":
    order = "<" if "--little-endian" in sys.argv else ">"
    name = "synthetic_le" if order == "<" else "synthetic"
    blob, exp = build(order)
    (OUT / f"{name}.pklg").write_bytes(blob)
    (OUT / "synthetic.expected.json").write_text(json.dumps(exp, indent=1) + "\n")
    print(f"wrote {name}.pklg ({len(blob)} bytes)")
