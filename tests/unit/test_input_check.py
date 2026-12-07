"""디지털 무음 감지와 OS별 분기 (macOS·Windows 공통 지원)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from dbmeter.app.config import MeterSettings
from dbmeter.app.input_check import DigitalSilenceWatch
from dbmeter.app.pipeline import create_pipeline
from dbmeter.capture.devices import (
    CORE_AUDIO,
    OsPlatform,
    current_platform,
    exclusive_mode_available,
    mic_permission_hint,
    os_processing_warning,
)
from dbmeter.capture.synthetic_source import SyntheticSource, white_noise
from dbmeter.core.types import LevelReading, Response, Weighting
from dbmeter.ui import i18n

OFFSET = 120.0


def _reading(elapsed_s: float, peak_db: float) -> LevelReading:
    return LevelReading(
        t=elapsed_s,
        spl=peak_db,
        leq=peak_db,
        lmax=peak_db,
        lmin=peak_db,
        peak=peak_db,
        weighting=Weighting.A,
        response=Response.FAST,
        elapsed_s=elapsed_s,
        interval_peak=peak_db,
    )


ZERO_DB = OFFSET - 200.0  # 샘플이 전부 0일 때의 Peak (POWER_FLOOR)


def test_silence_reported_after_hold_and_cleared() -> None:
    changes: list[bool] = []
    w = DigitalSilenceWatch(OFFSET, changes.append, hold_s=2.0)
    for i in range(1, 20):  # 1.9 s
        w.on_reading(_reading(i * 0.1, ZERO_DB))
    assert changes == []
    for i in range(20, 25):
        w.on_reading(_reading(i * 0.1, ZERO_DB))
    assert changes == [True]
    assert w.silent
    w.on_reading(_reading(2.5, OFFSET - 90.0))  # 신호 돌아옴
    assert changes == [True, False]


def test_quiet_but_real_signal_is_not_silence() -> None:
    """아주 조용한 방(-110 dBFS)도 0은 아니다."""
    changes: list[bool] = []
    w = DigitalSilenceWatch(OFFSET, changes.append, hold_s=0.5)
    for i in range(1, 50):
        w.on_reading(_reading(i * 0.1, OFFSET - 110.0))
    assert changes == []


def test_nan_and_reset_handled() -> None:
    changes: list[bool] = []
    w = DigitalSilenceWatch(OFFSET, changes.append, hold_s=1.0)
    w.on_reading(_reading(0.1, math.nan))
    w.on_reading(_reading(5.0, ZERO_DB))
    w.on_reading(_reading(0.1, ZERO_DB))  # 리셋으로 경과 시간이 줄어듦 → 다시 셈
    w.on_reading(_reading(0.5, ZERO_DB))
    assert changes == []
    w.on_reading(_reading(1.2, ZERO_DB))
    assert changes == [True]


@pytest.mark.parametrize(("dbfs", "silent"), [(None, True), (-100.0, False)])
def test_end_to_end_with_pipeline(dbfs: float | None, silent: bool) -> None:
    """실제 파이프라인 출력(판독값)으로 0 신호와 매우 작은 잡음을 구분한다."""
    settings = MeterSettings(offset_db=OFFSET)
    n = settings.sample_rate * 4
    if dbfs is None:
        x = np.zeros(n, dtype=np.float32)
    else:
        x = white_noise(dbfs, 4.0, settings.sample_rate, seed=1)
    changes: list[bool] = []
    watch = DigitalSilenceWatch(OFFSET, changes.append)
    pipeline = create_pipeline(settings, SyntheticSource(x, settings.sample_rate, 1024))
    pipeline.add_sink(watch)
    pipeline.run()
    assert watch.silent is silent


# ------------------------------------------------------------------ 플랫폼
@pytest.mark.parametrize(
    ("raw", "expected"),
    [("win32", OsPlatform.WINDOWS), ("darwin", OsPlatform.MACOS), ("linux", OsPlatform.LINUX)],
)
def test_current_platform(raw: str, expected: OsPlatform) -> None:
    assert current_platform(raw) is expected


def test_exclusive_mode_only_on_windows() -> None:
    assert exclusive_mode_available(OsPlatform.WINDOWS)
    assert not exclusive_mode_available(OsPlatform.MACOS)
    assert not exclusive_mode_available(OsPlatform.LINUX)


def test_core_audio_has_no_os_processing_warning() -> None:
    assert os_processing_warning(CORE_AUDIO, exclusive=False) is None


def test_permission_hints_exist_for_every_platform() -> None:
    assert "개인정보 보호 및 보안" in mic_permission_hint(OsPlatform.MACOS)
    assert "마이크" in mic_permission_hint(OsPlatform.WINDOWS)
    keys = set(i18n.keys())
    for p in OsPlatform:
        assert f"perm.{p.value}" in keys
