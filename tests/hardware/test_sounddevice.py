"""실제 마이크가 필요한 테스트: uv run pytest -m hardware"""

from __future__ import annotations

import itertools
import math

import pytest

from dbmeter.capture.sounddevice_source import SoundDeviceSource, list_input_devices
from dbmeter.core.types import Response, Weighting
from dbmeter.dsp.metrics import LevelMeter

pytestmark = pytest.mark.hardware


def test_has_input_device() -> None:
    assert list_input_devices(), "입력 장치가 없음"


def test_capture_produces_finite_levels() -> None:
    src = SoundDeviceSource(sample_rate=48_000, block_size=1024)
    meter = LevelMeter(Weighting.A, Response.FAST, 48_000, offset_db=120.0)
    readings = []
    for block in itertools.islice(src.blocks(), 50):  # 약 1 s
        readings.extend(meter.process(block))
    src.close()
    assert len(readings) >= 9
    assert all(math.isfinite(r.leq) for r in readings)
    assert src.overrun_count == 0
