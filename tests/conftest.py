import os
from pathlib import Path

import pytest

from mavforge.registry import Registry
from mavforge.xmlio import load_dialect

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "examples" / "drone_health.xml"


@pytest.fixture(scope="session")
def registry():
    r = Registry()
    if not r.available:
        pytest.skip("upstream definitions not installed (run: mavforge fetch-definitions)")
    return r


@pytest.fixture
def example():
    return load_dialect(EXAMPLE)
