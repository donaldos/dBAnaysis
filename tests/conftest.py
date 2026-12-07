from __future__ import annotations

import pytest

# 테스트 기준: offset 120 dB에서 level_db=-26 → 94 dB SPL
TEST_OFFSET_DB = 120.0
REF_LEVEL_DB = 94.0 - TEST_OFFSET_DB


@pytest.fixture(params=[48_000, 44_100], ids=["48k", "44k1"])
def sample_rate(request: pytest.FixtureRequest) -> int:
    return int(request.param)
