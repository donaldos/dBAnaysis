"""설정 저장·보정 프로필 적용·세션 기록·자동 보정 실행 통합 테스트."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from dbmeter.app.calibration_run import CalibrationRun
from dbmeter.app.config import Language, MeterSettings, ThemeName, load_settings, save_settings
from dbmeter.app.paths import AppPaths, default_paths
from dbmeter.app.pipeline import create_pipeline, create_services
from dbmeter.app.services import AppServices
from dbmeter.app.session import MeasurementSession
from dbmeter.calibration.profile import CalibrationReference, ReferenceKind
from dbmeter.capture.devices import InputDeviceInfo, os_processing_warning
from dbmeter.capture.synthetic_source import SyntheticSource, sine
from dbmeter.core.errors import AudioDeviceError
from dbmeter.core.types import Response, Weighting
from tests.conftest import TEST_OFFSET_DB

MIC = InputDeviceInfo(18, "마이크 배열", "Windows WASAPI", 2, 48_000.0, True)


def _resolver(device: int | str | None) -> InputDeviceInfo:
    if device in (None, 18, "마이크"):
        return MIC
    raise AudioDeviceError(f"없음: {device}")


@pytest.fixture
def services(isolated_user_dirs: Path) -> AppServices:
    svc = create_services()
    svc.device_resolver = _resolver
    return svc


# ------------------------------------------------------------------ 경로·설정
def test_paths_follow_dbmeter_home(isolated_user_dirs: Path) -> None:
    p = default_paths()
    assert p.settings_file == isolated_user_dirs / "config" / "settings.json"
    assert p.sessions_db == isolated_user_dirs / "data" / "sessions.db"


def test_settings_roundtrip_and_precedence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "settings.json"
    s = MeterSettings(
        weighting=Weighting.C, theme=ThemeName.LIGHT, language=Language.EN, zone_warn_db=65.0
    )
    save_settings(s, path)
    saved = json.loads(path.read_text("utf-8"))
    assert "offset_db" not in saved  # 보정값은 프로필에만 저장
    assert "source" not in saved

    loaded = load_settings(path)
    assert loaded.weighting is Weighting.C
    assert loaded.theme is ThemeName.LIGHT
    assert loaded.zone_warn_db == 65.0

    monkeypatch.setenv("DBMETER_WEIGHTING", "Z")  # 환경 변수 > 파일
    assert load_settings(path).weighting is Weighting.Z
    assert load_settings(path, weighting=Weighting.A).weighting is Weighting.A  # 인자 > 환경 변수


def test_corrupt_settings_file_falls_back(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text('{"zone_warn_db": "loud"}', "utf-8")
    assert load_settings(path).zone_warn_db == 70.0
    path.write_text("{ not json", "utf-8")
    assert load_settings(path).weighting is Weighting.A


def test_zone_order_validated() -> None:
    with pytest.raises(ValueError, match="zone_warn_db"):
        MeterSettings(zone_warn_db=90.0, zone_danger_db=80.0)


# ------------------------------------------------------------------ 측정 준비
def test_prepare_applies_profile(services: AppServices) -> None:
    settings = MeterSettings()
    setup = services.prepare(settings)
    assert not setup.calibrated
    assert setup.settings.offset_db == settings.offset_db
    assert setup.device_id == "Windows WASAPI:마이크 배열"

    ref = CalibrationReference(kind=ReferenceKind.CALIBRATOR, level_db=94.0)
    services.save_calibration(setup, 126.5, ref)
    setup2 = services.prepare(settings)
    assert setup2.calibrated
    assert setup2.settings.offset_db == 126.5
    # 샘플레이트가 다르면 별도 프로필
    assert not services.prepare(settings.model_copy(update={"sample_rate": 44_100})).calibrated

    assert services.reset_calibration(setup2)
    assert not services.prepare(settings).calibrated


def test_prepare_copies_band_corrections(services: AppServices) -> None:
    settings = MeterSettings(band_corrections={"500": 9.0})  # 이전 장치의 값이 남아 있어도
    setup = services.prepare(settings)
    assert setup.settings.band_corrections == {}  # 프로필이 없으면 비운다

    ref = CalibrationReference(kind=ReferenceKind.CALIBRATOR, level_db=94.0)
    profile = services.save_calibration(setup, 121.0, ref)
    services.profiles.save(profile.model_copy(update={"band_corrections": {"1000": -0.7}}))
    setup2 = services.prepare(settings)
    assert setup2.settings.band_corrections == {"1000": -0.7}


def test_new_device_detection(services: AppServices) -> None:
    settings = MeterSettings()
    setup = services.prepare(settings)
    assert services.is_new_device(setup)
    remembered = services.remember_device(settings, setup)
    assert not services.is_new_device(services.prepare(remembered))
    assert services.load_settings().last_device_id == setup.device_id  # 파일에 저장됨


def test_synthetic_source_is_never_calibrated(services: AppServices) -> None:
    setup = services.prepare(MeterSettings(source="synthetic"))
    assert not setup.is_device
    assert not services.is_new_device(setup)
    with pytest.raises(ValueError, match="마이크"):
        services.save_calibration(
            setup, 120.0, CalibrationReference(kind=ReferenceKind.CALIBRATOR, level_db=94.0)
        )


@pytest.mark.parametrize(
    ("host_api", "exclusive", "warns"),
    [
        ("Windows WASAPI", True, False),
        ("Windows WASAPI", False, True),
        ("MME", False, True),
        ("Windows WDM-KS", False, False),
        ("PulseAudio", False, True),
        ("Core Audio", False, False),
    ],
)
def test_os_processing_warning(host_api: str, exclusive: bool, warns: bool) -> None:
    assert (os_processing_warning(host_api, exclusive=exclusive) is not None) is warns


# ------------------------------------------------------------------ 기록
def _tone_factory(level_db: float, seconds: float, realtime: bool = False):  # type: ignore[no-untyped-def]
    def factory(settings: MeterSettings):  # type: ignore[no-untyped-def]
        x = sine(1000.0, level_db - TEST_OFFSET_DB, seconds, settings.sample_rate)
        return create_pipeline(
            settings, SyntheticSource(x, settings.sample_rate, 1024, realtime=realtime)
        )

    return factory


def test_measurement_is_recorded(services: AppServices) -> None:
    setup = services.prepare(MeterSettings(offset_db=TEST_OFFSET_DB))
    finished: list[int] = []
    session = MeasurementSession(_tone_factory(70.0, 3.0))
    session.start(setup.settings, services.recording_sinks(setup, finished.append))
    session.wait(10)
    assert len(finished) == 1
    record = services.repository.get_session(finished[0])
    assert record is not None
    assert record.meta.device_id == setup.device_id
    assert not record.meta.calibrated
    assert record.stats is not None
    assert record.stats.leq == pytest.approx(70.0, abs=0.05)
    assert len(services.repository.get_summaries(finished[0])) == 3


def test_recording_disabled(services: AppServices) -> None:
    setup = services.prepare(MeterSettings(record_sessions=False))
    assert services.recording_sinks(setup) == []


# ------------------------------------------------------------------ 자동 보정
def test_auto_calibration_run_end_to_end(services: AppServices) -> None:
    """교정기 94 dB 신호가 현재 오프셋에서 91 dB로 읽힘 → 새 오프셋 = 123 dB."""
    setup = services.prepare(MeterSettings(offset_db=TEST_OFFSET_DB, weighting=Weighting.A))
    run = CalibrationRun(MeasurementSession(_tone_factory(91.0, 30.0)))
    results = []
    run.start(setup, 94.0, duration_s=2.0, on_finished=results.append)
    result = run.wait(10)
    assert result is not None
    assert result.succeeded, result.message
    assert result.new_offset_db == pytest.approx(123.0, abs=0.05)
    assert results == [result]
    assert not run.running  # 끝나면 스스로 멈춘다

    profile = services.save_calibration(
        setup,
        result.new_offset_db,
        CalibrationReference(kind=ReferenceKind.CALIBRATOR, level_db=94.0, description="테스트"),
    )
    assert services.prepare(MeterSettings()).settings.offset_db == profile.offset_db


def test_auto_calibration_fails_when_source_ends_early(services: AppServices) -> None:
    setup = services.prepare(MeterSettings(offset_db=TEST_OFFSET_DB))
    run = CalibrationRun(MeasurementSession(_tone_factory(94.0, 1.5)))
    run.start(setup, 94.0, duration_s=5.0)
    result = run.wait(10)
    assert result is not None
    assert not result.succeeded
    assert "중단" in result.message
    assert math.isnan(result.new_offset_db)


def test_auto_calibration_cancel(services: AppServices) -> None:
    setup = services.prepare(MeterSettings(offset_db=TEST_OFFSET_DB))
    run = CalibrationRun(MeasurementSession(_tone_factory(94.0, 30.0, realtime=True)))
    run.start(setup, 94.0, duration_s=5.0)
    run.cancel()
    result = run.wait(5)
    assert result is not None
    assert result.message == "취소됨"
    assert not run.running


def test_calibration_uses_z_fast_regardless_of_user_settings(services: AppServices) -> None:
    setup = services.prepare(
        MeterSettings(offset_db=TEST_OFFSET_DB, weighting=Weighting.A, response=Response.SLOW)
    )
    seen = []

    def factory(settings: MeterSettings):  # type: ignore[no-untyped-def]
        seen.append((settings.weighting, settings.response))
        return _tone_factory(94.0, 4.0)(settings)

    run = CalibrationRun(MeasurementSession(factory))
    run.start(setup, 94.0, duration_s=1.0)
    run.wait(10)
    assert seen == [(Weighting.Z, Response.FAST)]


def test_app_paths_dataclass() -> None:
    p = AppPaths(Path("c"), Path("d"))
    assert p.profiles_dir == Path("d") / "profiles"
