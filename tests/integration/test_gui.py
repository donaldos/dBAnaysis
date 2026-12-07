"""GUI 통합: 실제 컨트롤러·ViewModel·창 + 합성 신호 파이프라인 (pytest-qt)."""

from __future__ import annotations

import math
from collections.abc import Iterator
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from dbmeter.app.config import MeterSettings, ThemeName
from dbmeter.app.pipeline import MeasurementPipeline, create_pipeline, create_services
from dbmeter.app.services import AppServices
from dbmeter.capture.devices import InputDeviceInfo
from dbmeter.capture.synthetic_source import SyntheticSource, sine
from dbmeter.core.errors import AudioDeviceError
from dbmeter.ui.qt import theme
from dbmeter.ui.qt.app import build_window
from dbmeter.ui.qt.main_window import MainWindow
from dbmeter.ui.qt.viewmodels.calibration_viewmodel import AutoState

MIC = InputDeviceInfo(18, "마이크 배열", "Windows WASAPI", 2, 48_000.0, True)
TONE_DBFS = 91.0 - 120.0  # 기본 오프셋(120)에서 91 dB로 읽히는 1 kHz 사인


def _resolver(device: int | str | None) -> InputDeviceInfo:
    if device in (None, 18, "마이크 배열, Windows WASAPI"):
        return MIC
    raise AudioDeviceError(f"없음: {device}")


def _factory(seconds: float) -> object:
    def factory(settings: MeterSettings) -> MeasurementPipeline:
        x = sine(1000.0, TONE_DBFS, seconds, settings.sample_rate)
        return create_pipeline(settings, SyntheticSource(x, settings.sample_rate, 1024))

    return factory


@pytest.fixture
def services(isolated_user_dirs: Path) -> AppServices:
    svc = create_services()
    svc.device_resolver = _resolver
    return svc


@pytest.fixture
def asked() -> list[str]:
    return []


def _window(
    qtbot: QtBot, services: AppServices, asked: list[str], seconds: float, answer: bool = True
) -> Iterator[MainWindow]:
    def ask(_parent: object, title: str, _text: str) -> bool:
        asked.append(title)
        return answer

    window = build_window(
        services,
        services.load_settings(),
        pipeline_factory=_factory(seconds),  # type: ignore[arg-type]
        device_lister=lambda: [MIC],
        ask=ask,  # type: ignore[arg-type]
    )
    qtbot.addWidget(window)
    yield window
    window.close()


@pytest.fixture
def short_window(qtbot: QtBot, services: AppServices, asked: list[str]) -> Iterator[MainWindow]:
    yield from _window(qtbot, services, asked, seconds=3.0)


@pytest.fixture
def long_window(qtbot: QtBot, services: AppServices, asked: list[str]) -> Iterator[MainWindow]:
    yield from _window(qtbot, services, asked, seconds=30.0)


def test_measurement_records_session_and_asks_about_new_device(
    qtbot: QtBot, short_window: MainWindow, asked: list[str], services: AppServices
) -> None:
    w = short_window
    vm = w.meter_vm
    with qtbot.waitSignal(w.history_vm.changed, timeout=10_000):
        vm.start()  # 3 s 신호 → 끝나면 세션 저장
    qtbot.waitUntil(lambda: not vm.running, timeout=10_000)
    vm.flush()

    # 새 장치 + 보정 없음 → 보정 여부 질문, '예' → 보정 탭
    assert len(asked) == 1
    assert w.tabs.currentWidget() is w.calibration_page
    assert vm.needs_calibration
    assert vm.leq == pytest.approx(91.0, abs=0.1)

    # 같은 장치는 다시 묻지 않는다
    assert services.load_settings().last_device_id == MIC.device_id

    assert len(w.history_vm.sessions) == 1
    record = w.history_vm.sessions[0]
    assert record.stats is not None
    assert record.stats.leq == pytest.approx(91.0, abs=0.1)
    w.tabs.setCurrentWidget(w.history_page)
    w.history_vm.select(record.id)
    x, _, _ = w.history_vm.chart_data()
    assert len(x) == 3


def test_auto_calibration_from_gui(
    qtbot: QtBot, long_window: MainWindow, services: AppServices
) -> None:
    w = long_window
    cal = w.calibration_vm
    w.show_calibration()
    w._controller.refresh_setup()
    assert cal.can_calibrate
    cal.reference_db = 94.0
    cal.duration_s = 1.0
    with qtbot.waitSignal(w._controller.calibration_finished, timeout=15_000):
        cal.start_auto()
    assert cal.state is AutoState.DONE
    assert cal.result is not None
    assert cal.result.succeeded, cal.result.message
    assert cal.result.new_offset_db == pytest.approx(123.0, abs=0.05)

    cal.save_auto()
    assert cal.state is AutoState.IDLE
    setup = w._controller.setup
    assert setup is not None
    assert setup.profile is not None
    assert setup.settings.offset_db == pytest.approx(123.0, abs=0.05)
    assert not w.meter_vm.needs_calibration
    assert "123.0" in cal.status_text()
    assert services.profiles.load(MIC.device_id, 48_000) is not None


def test_manual_calibration_from_gui(long_window: MainWindow) -> None:
    w = long_window
    w._controller.refresh_setup()
    cal = w.calibration_vm
    cal.manual_measured_db = 91.0
    cal.manual_reference_db = 93.0
    cal.apply_manual()
    setup = w._controller.setup
    assert setup is not None
    assert setup.settings.offset_db == pytest.approx(122.0)


def test_settings_save_applies_theme_and_persists(
    short_window: MainWindow, services: AppServices
) -> None:
    w = short_window
    s = w.settings_vm
    s.set_value("theme", ThemeName.LIGHT)
    s.set_value("display_floor_db", 20.0)
    assert s.save()
    assert theme.current() is theme.LIGHT
    assert w.meter_vm.settings.display_floor_db == 20.0
    saved = services.load_settings()
    assert saved.theme is ThemeName.LIGHT
    assert saved.display_floor_db == 20.0
    theme.apply(ThemeName.DARK)


def test_zero_input_shows_permission_banner(
    qtbot: QtBot, services: AppServices, asked: list[str]
) -> None:
    """macOS·Windows는 마이크 권한이 없으면 0으로 채운 신호를 준다 → 경고 배너."""
    import numpy as np

    def zeros(settings: MeterSettings) -> MeasurementPipeline:
        x = np.zeros(settings.sample_rate * 30, dtype=np.float32)
        return create_pipeline(
            settings, SyntheticSource(x, settings.sample_rate, 1024, realtime=True)
        )

    window = build_window(
        services,
        services.load_settings(),
        pipeline_factory=zeros,
        device_lister=lambda: [MIC],
        ask=lambda *_: False,  # type: ignore[arg-type]
    )
    qtbot.addWidget(window)
    window.show()
    try:
        assert window.meter_page.silent_banner.isHidden()
        window.meter_vm.start()
        qtbot.waitUntil(lambda: window.meter_vm.input_silent, timeout=10_000)
        assert not window.meter_page.silent_banner.isHidden()
        assert "0" in window.meter_page.silent_banner.label.text()
        window.meter_vm.stop()
        assert not window.meter_vm.input_silent
    finally:
        window.close()


def test_exclusive_mode_hidden_on_macos(
    qtbot: QtBot, services: AppServices, asked: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from dbmeter.ui.qt.pages import settings_page

    monkeypatch.setattr(settings_page, "exclusive_mode_available", lambda: False)
    w = next(_window(qtbot, services, asked, seconds=1.0))
    w.show()
    w.tabs.setCurrentWidget(w.settings_page)
    assert not w.settings_page.exclusive_check.isVisible()
    assert w.settings_page.record_check.isVisible()
    w.close()


def test_theme_sets_application_palette(short_window: MainWindow) -> None:
    """OS 다크/라이트 모드가 대화상자 등에 섞이지 않도록 앱 팔레트를 테마로 지정한다."""
    from PySide6.QtGui import QPalette
    from PySide6.QtWidgets import QApplication

    for name, pal in ((ThemeName.LIGHT, theme.LIGHT), (ThemeName.DARK, theme.DARK)):
        theme.apply(name)
        app = QApplication.instance()
        assert isinstance(app, QApplication)
        assert app.palette().color(QPalette.ColorRole.Window).name() == pal.bg
        assert app.property("dbmeterFusionStyle")


def test_analysis_tabs_and_alert_from_gui(
    qtbot: QtBot, services: AppServices, asked: list[str]
) -> None:
    """91 dB 톤 + 임계치 85 dB → 스펙트럼·스펙트로그램·도시미터 데이터, 알림 배너와 소리."""
    settings = services.load_settings().model_copy(
        update={"alert_enabled": True, "alert_threshold_db": 85.0, "alert_hold_s": 0.5}
    )
    beeps: list[int] = []

    def realtime(s: MeterSettings) -> MeasurementPipeline:
        x = sine(1000.0, TONE_DBFS, 30.0, s.sample_rate)
        return create_pipeline(s, SyntheticSource(x, s.sample_rate, 1024, realtime=True))

    w = build_window(
        services,
        settings,
        pipeline_factory=realtime,
        device_lister=lambda: [MIC],
        ask=lambda *_: False,  # type: ignore[arg-type]
        beep=lambda: beeps.append(1),
    )
    qtbot.addWidget(w)
    w.show()
    try:
        alert = w.vms.alert
        assert w.meter_page.alert_banner.isHidden()
        with qtbot.waitSignal(alert.alert_started, timeout=10_000):
            w.meter_vm.start()
        assert beeps == [1]
        qtbot.waitUntil(lambda: not w.meter_page.alert_banner.isHidden(), timeout=5_000)
        qtbot.waitUntil(lambda: w.vms.dosimeter.result is not None, timeout=10_000)
        qtbot.waitUntil(lambda: w.vms.spectrogram.frames > 5, timeout=5_000)

        spec = w.vms.spectrum
        assert spec.frame is not None
        f, _ = spec.dominant
        assert f == pytest.approx(1000.0, rel=0.01)
        nominal, values = spec.band_data()
        assert values[nominal.index(1000.0)] == pytest.approx(91.0, abs=0.5)
        r = w.vms.dosimeter.result
        assert r is not None
        assert r.dose_pct > 0
        for page in (w.spectrum_page, w.spectrogram_page, w.dosimeter_page, w.alert_page):
            w.tabs.setCurrentWidget(page)
            assert not w.grab().isNull()

        # 리셋하면 분석 화면도 비운다
        w.meter_vm.reset()
        assert w.vms.spectrogram.frames == 0
        w.meter_vm.stop()
        assert not alert.active
        assert alert.log
        assert not math.isnan(alert.log[0].duration_s)
    finally:
        w.close()


def test_all_tabs_render(qtbot: QtBot, short_window: MainWindow) -> None:
    w = short_window
    w.show()
    qtbot.waitExposed(w)
    for i in range(w.tabs.count()):
        w.tabs.setCurrentIndex(i)
        assert not w.grab().isNull()
