"""기준 WAV 회귀 테스트 (CLAUDE.md 11절: 정확도 영향 변경 시 반드시 실행).

기대값은 tests/data/expected.json. 의도한 변경이면 make_reference --update로 갱신하고
근거를 PR에 남긴다.
"""

from __future__ import annotations

import json

import pytest

from tests.data.make_reference import DATA_DIR, EXPECTED_PATH, OFFSET_DB, REFERENCES, measure

TOLERANCE_DB = 0.01

EXPECTED = json.loads(EXPECTED_PATH.read_text("utf-8"))


@pytest.mark.parametrize("name", sorted(REFERENCES))
def test_reference_regression(name: str) -> None:
    got = measure(DATA_DIR / name)
    for combo, fields in EXPECTED[name].items():
        for field, value in fields.items():
            actual = got[combo][field]
            if value is None:
                assert actual is None, f"{name} {combo} {field}"
            else:
                assert actual == pytest.approx(value, abs=TOLERANCE_DB), f"{name} {combo} {field}"


@pytest.mark.parametrize("name", ["sine_1k_94db_48k.wav", "sine_1k_94db_44k1.wav"])
def test_reference_sine_is_94db(name: str) -> None:
    """기대값 파일과 별개로, 1 kHz 94 dB 기준 WAV는 이론값과 ±0.1 dB (24-bit 양자화 포함)."""
    assert OFFSET_DB == 120.0
    for combo, fields in measure(DATA_DIR / name).items():
        assert fields["leq"] == pytest.approx(94.0, abs=0.1), combo
