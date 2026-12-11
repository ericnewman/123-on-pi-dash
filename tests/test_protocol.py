"""Driven by testdata/vectors.json, which the Swift tests also use."""

import pytest

from conftest import VECTORS
from tune123.protocol import Frame, FrameError, FrameId, decode, encode_value, parse, split

V = VECTORS


@pytest.mark.parametrize("v", V["decode"], ids=lambda v: v["hex"])
def test_decode(v):
    name, got = decode(parse(bytes.fromhex(v["hex"])))
    assert name == v["field"]
    assert got == pytest.approx(v["value"], abs=v["tol"])


@pytest.mark.parametrize("v", V["decode"], ids=lambda v: v["hex"])
def test_bytes_roundtrip(v):
    data = bytes.fromhex(v["hex"])
    assert parse(data).encode() == data[:4] + b" "     # encode always ends in a space


@pytest.mark.parametrize("v", V["encode_roundtrip"], ids=lambda v: f'{v["id"]:#x}={v["value"]}')
def test_encode_roundtrip(v):
    _, got = decode(parse(encode_value(FrameId(v["id"]), v["value"]).encode()))
    assert got == pytest.approx(v["value"], abs=v["tol"])


@pytest.mark.parametrize("v", V["encode_clamp"])
def test_encode_clamps(v):
    assert encode_value(FrameId(v["id"]), v["value"]).raw == v["raw"]


@pytest.mark.parametrize("v", V["corrupt"], ids=lambda v: v["why"])
def test_rejects_corrupt(v):
    with pytest.raises(FrameError):
        parse(bytes.fromhex(v["hex"]))


@pytest.mark.parametrize("fid", V["unknown_ids"])
def test_unknown_id_is_ignored(fid):
    assert decode(Frame(fid, 0)) is None


def test_split_multi_frame_payload():
    a, b = (bytes.fromhex(V["decode"][i]["hex"]) for i in (0, 3))
    assert list(split(a + b)) == [a, b]
    with pytest.raises(FrameError):
        list(split(a + b"\x30"))


@pytest.mark.parametrize("v", V["stream"], ids=lambda v: v["why"])
def test_frame_stream(v):
    from tune123.protocol import FrameStream
    s = FrameStream()
    got = [f.hex() for chunk in v["chunks"] for f in s.feed(bytes.fromhex(chunk))]
    assert got == v["frames"]
    assert s.skipped == v["skipped"]


def test_frame_stream_never_emits_pin_digits():
    from tune123.protocol import FrameStream
    s = FrameStream()
    reply = b"\r11@\r00 00 00 00 00 00 37 38 33 32 30 30 \r"
    assert s.feed(reply) == [] and s.feed(reply) == []


def test_link_table_matches_vectors():
    from tune123.link import HEADLINE, LAMP, LinkState
    assert {s.value: {"headline": HEADLINE[s], "lamp": LAMP[s]} for s in LinkState} == V["link"]


def test_brsp_requests_match_vectors():
    from tune123.sources.ble import HANDSHAKE, KEEPALIVE
    assert [m.hex() for m in HANDSHAKE] == V["brsp"]["handshake"] and KEEPALIVE.hex() == V["brsp"]["keepalive"]


def test_nus_start_up_matches_vectors():
    from tune123.sources.ble import ALLOWED_RX, NUS_HANDSHAKE, NUS_KEEPALIVE_S, NUS_PAUSE_S
    n = V["nus"]
    assert [m.hex() for m in NUS_HANDSHAKE] == n["handshake"] and set(NUS_HANDSHAKE) <= ALLOWED_RX
    assert (NUS_PAUSE_S, NUS_KEEPALIVE_S) == (n["pause_s"], n["keepalive_s"])
