"""123\\TUNE+ BLE wire protocol (live-data frames).

Derived from the reverse-engineering notes in iafilius/123Tune-plus-Simulator
(2017-2019). Treat scaling constants as provisional until verified against a
capture from the real unit.

Wire format, one frame per notification on the Ctrl-TX characteristic:

    [ID, HI, LO, CSUM, 0x20]

HI/LO are ASCII hex digits ('0'-'9', 'A'-'F') forming one raw byte.
CSUM = ID + 0x10 + (HI - '0') + (LO - '0')   (raw ASCII arithmetic, so 'A'
contributes 17, not 10). Each field is that raw byte times a scale.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from typing import Iterator

FRAME_LEN = 5
TERMINATOR = 0x20
# Frames end in a space, or a CR: over NUS, Eric's unit ends every tenth frame with CR (garage
# capture, 2026-11-16). Reply text can't pass for a frame either way: it has a space every two
# or three characters, and a frame needs four non-space characters in a row.
TERMINATORS = frozenset((0x20, 0x0D))
_HEX = b"0123456789ABCDEF"


class FrameId(IntEnum):
    RPM = 0x30
    ADVANCE = 0x31
    MAP = 0x32
    TEMPERATURE = 0x33
    TUNING = 0x34
    CURRENT = 0x35
    VOLTAGE = 0x41
    UNKNOWN_42 = 0x42


# field name, raw -> engineering units, engineering units -> raw
_SCALES: dict[FrameId, tuple[str, float, float]] = {
    # name,          multiply,     offset
    FrameId.RPM:         ("rpm", 50.0, 0.0),
    FrameId.ADVANCE:     ("advance_deg", 0.2, 0.0),
    FrameId.MAP:         ("map_kpa", 1.0, 0.0),
    FrameId.TEMPERATURE: ("temp_c", 1.0, -30.0),
    FrameId.CURRENT:     ("current_a", 1.85 / 16, 0.0),
    FrameId.VOLTAGE:     ("voltage_v", 14.1 / 64, 0.0),
    FrameId.TUNING:      ("tuning_raw", 1.0, 0.0),
}


class FrameError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Frame:
    id: int
    raw: int  # 0..255, the byte encoded by the two hex digits

    def encode(self) -> bytes:
        hi, lo = _HEX[self.raw >> 4], _HEX[self.raw & 0x0F]
        return bytes((self.id, hi, lo, checksum(self.id, hi, lo), TERMINATOR))


def checksum(frame_id: int, hi: int, lo: int) -> int:
    return (frame_id + 0x10 + (hi - 0x30) + (lo - 0x30)) & 0xFF


def parse(data: bytes) -> Frame:
    if len(data) != FRAME_LEN:
        raise FrameError(f"length {len(data)} != {FRAME_LEN}")
    fid, hi, lo, csum, term = data
    if term not in TERMINATORS:
        raise FrameError(f"bad terminator 0x{term:02X}")
    if hi not in _HEX or lo not in _HEX:
        raise FrameError(f"non-hex digits {data[1:3]!r}")
    if checksum(fid, hi, lo) != csum:
        raise FrameError(f"checksum 0x{csum:02X} != 0x{checksum(fid, hi, lo):02X}")
    return Frame(fid, int(bytes((hi, lo)), 16))


def split(payload: bytes) -> Iterator[bytes]:
    """Yield 5-byte frames from a notification that may carry several."""
    if len(payload) % FRAME_LEN:
        raise FrameError(f"payload length {len(payload)} not a multiple of {FRAME_LEN}")
    for i in range(0, len(payload), FRAME_LEN):
        yield payload[i : i + FRAME_LEN]


_LIVE_IDS = frozenset(int(f) for f in FrameId)


class FrameStream:
    """Byte stream -> live frames.

    BRSP is a serial link: replies to the app's read requests (curve blocks, the
    `11@` security block, the `v@` version) share the TX characteristic
    with live frames and may be split across notifications. We lock onto the 5-byte
    frame shape plus checksum and discard everything else unread, so command replies
    (and security settings) never reach decoding or logs. Hex-and-space reply text can't
    form a valid frame, so the stream stays in sync without knowing reply formats.
    """

    def __init__(self):
        self._buf = bytearray()
        self.skipped = 0          # bytes discarded (replies, noise)

    def feed(self, data: bytes) -> list[bytes]:
        b = self._buf
        b += data
        out, i, n = [], 0, len(b)
        while n - i >= FRAME_LEN:
            if b[i] in _LIVE_IDS and b[i + 4] in TERMINATORS:
                cand = bytes(b[i:i + FRAME_LEN])
                try:
                    parse(cand)
                    out.append(cand)
                    i += FRAME_LEN
                    continue
                except FrameError:
                    pass
            i += 1
            self.skipped += 1
        del b[:i]                 # keep up to 4 bytes: a frame may continue in the next chunk
        return out


def decode(frame: Frame) -> tuple[str, float] | None:
    """Return (field, value) or None for frame IDs we don't interpret."""
    try:
        name, mul, off = _SCALES[FrameId(frame.id)]
    except (ValueError, KeyError):
        return None
    return name, frame.raw * mul + off


def encode_value(frame_id: FrameId, value: float) -> Frame:
    """Inverse of decode; clamps to the representable range."""
    _, mul, off = _SCALES[frame_id]
    raw = round((value - off) / mul)
    return Frame(frame_id, max(0, min(255, raw)))
