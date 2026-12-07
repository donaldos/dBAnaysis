"""보정 프로필·보정 계산."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from dbmeter.calibration.calibrator import (
    AutoCalibrationState,
    AutoCalibrator,
    CalibrationError,
    compute_offset,
)
from dbmeter.calibration.profile import (
    CalibrationProfile,
    CalibrationReference,
    ProfileStore,
    ReferenceKind,
    profile_filename,
    read_profile,
    write_profile,
)
from dbmeter.capture.synthetic_source import SyntheticSource, white_noise
from dbmeter.capture.synthetic_source import sine as make_sine
from dbmeter.core.types import LevelReading, Response, Weighting
from dbmeter.dsp.metrics import LevelMeter


def _profile(device_id: str = "WASAPI:마이크 배열", offset_db: float = 125.3) -> CalibrationProfile:
    return CalibrationProfile(
        device_id=device_id,
        mic_name="내장 마이크",
        sample_rate=48_000,
        offset_db=offset_db,
        reference=CalibrationReference(kind=ReferenceKind.CALIBRATOR, level_db=94.0),
    )


# ------------------------------------------------------------------ 프로필 저장소
def test_store_roundtrip(tmp_path: Path) -> None:
    store = ProfileStore(tmp_path / "profiles")
    p = _profile()
    store.save(p)
    loaded = store.load(p.device_id, 48_000)
    assert loaded == p
    assert store.load(p.device_id, 44_100) is None
    assert store.list() == [p]


def test_store_overwrites_same_device(tmp_path: Path) -> None:
    store = ProfileStore(tmp_path)
    store.save(_profile(offset_db=120.0))
    store.save(_profile(offset_db=121.0))
    assert len(store.list()) == 1
    loaded = store.load(_profile().device_id, 48_000)
    assert loaded is not None
    assert loaded.offset_db == 121.0


def test_store_delete(tmp_path: Path) -> None:
    store = ProfileStore(tmp_path)
    p = _profile()
    store.save(p)
    assert store.delete(p.device_id, 48_000)
    assert store.load(p.device_id, 48_000) is None
    assert not store.delete(p.device_id, 48_000)


def test_corrupt_profile_is_ignored(tmp_path: Path) -> None:
    store = ProfileStore(tmp_path)
    p = _profile()
    path = store.save(p)
    path.write_text("{ broken", encoding="utf-8")
    assert store.load(p.device_id, 48_000) is None
    assert store.list() == []


def test_filenames_are_safe_and_distinct() -> None:
    a = profile_filename("MME:마이크 (USB) / 1", 48_000)
    b = profile_filename("MME:마이크 (USB) / 2", 48_000)
    assert a != b
    assert "/" not in a
    assert ":" not in a


def test_export_import(tmp_path: Path) -> None:
    p = _profile()
    path = tmp_path / "exported.json"
    write_profile(p, path)
    assert json.loads(path.read_text("utf-8"))["offset_db"] == 125.3
    assert read_profile(path) == p


def test_offset_range_validated() -> None:
    with pytest.raises(ValueError, match="offset_db"):
        _profile(offset_db=250.0)


# ------------------------------------------------------------------ 수동 보정
def test_compute_offset() -> None:
    # 현재 오프셋 120에서 88 dB로 읽혔는데 기준 계측기는 94 dB → +6 dB 보정
    assert compute_offset(120.0, 88.0, 94.0) == pytest.approx(126.0)


@pytest.mark.parametrize("measured", [43.0, 145.0])
def test_compute_offset_rejects_large_correction(measured: float) -> None:
    with pytest.raises(CalibrationError, match="±50"):
        compute_offset(120.0, measured, 94.0)


def test_compute_offset_rejects_nan() -> None:
    with pytest.raises(CalibrationError):
        compute_offset(120.0, math.nan, 94.0)


# ------------------------------------------------------------------ 자동 보정
def _feed(cal: AutoCalibrator, signal_db_rms: float, offset_db: float, seconds: float) -> None:
    """합성 1 kHz 신호를 미터로 측정해 calibrator에 공급한다."""
    fs = 48_000
    meter = LevelMeter(Weighting.Z, Response.FAST, fs, offset_db=offset_db)
    x = make_sine(1000.0, signal_db_rms, seconds, fs)
    for block in SyntheticSource(x, fs, 1024).blocks():
        for r in meter.process(block):
            cal.on_reading(r)


def test_auto_calibration_success() -> None:
    # 실제 94 dB 교정기 신호인데 현재 오프셋(120)에서는 90 dB로 읽히는 상황
    signal_db = 90.0 - 120.0
    cal = AutoCalibrator(94.0, 120.0, duration_s=3.0, settle_s=1.0)
    _feed(cal, signal_db, 120.0, 5.0)
    result = cal.result
    assert result is not None
    assert result.succeeded, result.message
    assert cal.state is AutoCalibrationState.SUCCEEDED
    assert result.measured_db == pytest.approx(90.0, abs=0.05)
    assert result.new_offset_db == pytest.approx(124.0, abs=0.05)
    assert result.stddev_db < 0.05
    assert cal.progress == 1.0
    assert cal.wait(0)


def test_auto_calibration_after_offset_reads_reference() -> None:
    """보정 결과 오프셋으로 다시 재면 기준값이 나와야 한다 (왕복 검증)."""
    signal_db = 90.0 - 120.0
    cal = AutoCalibrator(114.0, 120.0, duration_s=2.0)
    _feed(cal, signal_db + 20.0, 120.0, 4.0)
    result = cal.result
    assert result is not None
    assert result.succeeded
    verify = AutoCalibrator(114.0, result.new_offset_db, duration_s=2.0)
    _feed(verify, signal_db + 20.0, result.new_offset_db, 4.0)
    assert verify.result is not None
    assert verify.result.measured_db == pytest.approx(114.0, abs=0.05)


def test_auto_calibration_fails_on_unstable_signal() -> None:
    fs = 48_000
    cal = AutoCalibrator(94.0, 120.0, duration_s=2.0, settle_s=0.5)
    meter = LevelMeter(Weighting.Z, Response.FAST, fs, offset_db=120.0)
    # 레벨이 계속 변하는 신호: 0.5초마다 10 dB씩 오르내림
    parts = [white_noise(-30.0 + (i % 2) * 10.0, 0.5, fs, seed=i) for i in range(8)]
    for block in SyntheticSource(np.concatenate(parts), fs, 1024).blocks():
        for r in meter.process(block):
            cal.on_reading(r)
    result = cal.result
    assert result is not None
    assert not result.succeeded
    assert "표준편차" in result.message
    assert math.isnan(result.new_offset_db)


def test_auto_calibration_fails_on_wrong_level() -> None:
    cal = AutoCalibrator(94.0, 120.0, duration_s=1.0, settle_s=0.5)
    _feed(cal, -100.0, 120.0, 2.0)  # 20 dB로 읽힘 → 보정량 +74 dB
    result = cal.result
    assert result is not None
    assert not result.succeeded
    assert "±50" in result.message


def test_auto_calibration_external_fail_and_ignore_after_done() -> None:
    cal = AutoCalibrator(94.0, 120.0, duration_s=1.0)
    cal.fail("장치 오류")
    assert cal.state is AutoCalibrationState.FAILED
    assert cal.result is not None
    assert cal.result.message == "장치 오류"
    reading = LevelReading(5.0, 94.0, 94.0, 94.0, 94.0, 97.0, Weighting.Z, Response.FAST, 5.0)
    cal.on_reading(reading)  # 끝난 뒤 들어온 값은 무시
    assert cal.result.message == "장치 오류"
