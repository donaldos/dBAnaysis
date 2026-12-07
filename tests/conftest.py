from __future__ import annotations

import os
from pathlib import Path

import pytest

# 테스트 기준: offset 120 dB에서 level_db=-26 → 94 dB SPL
TEST_OFFSET_DB = 120.0
REF_LEVEL_DB = 94.0 - TEST_OFFSET_DB


@pytest.fixture(autouse=True)
def isolated_user_dirs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """실제 사용자 설정·데이터 디렉터리를 쓰지 않게 하고 DBMETER_* 환경 변수를 비운다."""
    for key in list(os.environ):
        if key.startswith("DBMETER_"):
            monkeypatch.delenv(key)
    home = tmp_path / "dbmeter-home"
    monkeypatch.setenv("DBMETER_HOME", str(home))
    return home


@pytest.fixture(params=[48_000, 44_100], ids=["48k", "44k1"])
def sample_rate(request: pytest.FixtureRequest) -> int:
    return int(request.param)
