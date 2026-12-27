from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from flutter_qa.util import redact

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def _clean_redaction() -> Iterator[None]:
    redact.clear_registered()
    yield
    redact.clear_registered()


@pytest.fixture
def fixtures() -> Path:
    return FIXTURES
