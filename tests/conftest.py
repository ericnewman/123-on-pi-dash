import json
from pathlib import Path

import pytest

TESTDATA = Path(__file__).resolve().parent.parent / "testdata"
VECTORS = json.loads((TESTDATA / "vectors.json").read_text())


@pytest.fixture
def testdata() -> Path:
    return TESTDATA
