import json

import pytest

from tune123 import pklg
from tune123.sources.replay import read_log


@pytest.fixture
def expected(testdata):
    return json.loads((testdata / "synthetic.expected.json").read_text())


@pytest.mark.parametrize("name", ["synthetic.pklg", "synthetic_le.pklg"])
def test_import_synthetic_capture(testdata, expected, name):
    cap = pklg.load(testdata / name)

    assert [(e.opcode, e.handle, e.value.hex()) for e in cap.writes] == \
        [(w["opcode"], w["handle"], w["hex"]) for w in expected["writes"]]

    data = cap.data_notifications()
    assert {e.handle for e in data} == {expected["data_handle"]}
    assert [e.value.hex() for e in data] == expected["data_frames"]   # incl. fragmented one

    assert {str(h): u for h, u in cap.handle_uuids.items() if u != "2902"} == expected["handle_uuids"]
    assert cap.name(expected["data_handle"]).endswith("BRSP TX")
    assert cap.name(expected["data_handle"] + 1).endswith("CCCD (notify on/off)")


def test_cli_writes_replayable_log(testdata, expected, tmp_path, capsys):
    out = tmp_path / "x.log"
    pklg.main([str(testdata / "synthetic.pklg"), "-o", str(out)])
    report = capsys.readouterr().out
    assert "BRSP Mode" in report and "|PIN?|" in report
    recs = read_log(out)
    assert [b.hex() for _, b in recs] == expected["data_frames"]
    assert recs[0][0] == 0.0 and all(a[0] <= b[0] for a, b in zip(recs, recs[1:]))


def test_garbage_file_yields_nothing(tmp_path):
    p = tmp_path / "junk.pklg"
    p.write_bytes(b"\xff" * 64)
    cap = pklg.load(p)
    assert cap.events == [] and cap.data_notifications() == []
