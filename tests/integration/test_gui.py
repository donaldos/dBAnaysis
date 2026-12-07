"""GUI 통합: 합성 신호 → 세션 → 브리지 → ViewModel → 메인 창."""

from __future__ import annotations

import math
import time
from collections.abc import Iterator

import pytest
from pytestqt.qtbot import QtBot

from dbmeter.app.config import MeterSettings
from dbmeter.app.session import MeasurementSession
from dbmeter.core.types import LevelReading, Response, Weighting
from dbmeter.ui.qt.bridge import ReadingBridge, SessionController
from dbmeter.ui.qt.main_window import MainWindow
from dbmeter.ui.qt.viewmodels.meter_viewmodel import MeterViewModel


@pytest.fixture
def window(qtbot: QtBot) -> Iterator[MainWindow]:
    # 합성 분홍 잡음: Z 가중 약 65 dB
    settings = MeterSettings(source="synthetic", weighting=Weighting.Z)
    bridge = ReadingBridge()
    controller = SessionController(MeasurementSession(), settings, bridge)
    vm = MeterViewModel(controller, settings)
    bridge.reading.connect(vm.on_reading)
    bridge.error.connect(vm.on_error)
    bridge.finished.connect(vm.on_finished)
    win = MainWindow(vm, "test")
    qtbot.addWidget(win)
    win.show()
    yield win
    vm.stop()


def test_live_measurement_updates_window(qtbot: QtBot, window: MainWindow) -> None:
    window.start_button.click()
    assert window.start_button.text() == "정지"
    qtbot.waitUntil(lambda: window.big_label.text() != "--.-", timeout=3000)
    qtbot.wait(800)
    assert float(window.big_label.text()) == pytest.approx(65.0, abs=1.5)
    assert window.cards["leq"].value_text() != "--.-"
    window.start_button.click()
    assert window.start_button.text() == "시작"


def test_controls_follow_view_model(window: MainWindow) -> None:
    vm = window.view_model
    vm.set_peak_hold(True)
    vm.set_weighting(Weighting.C)
    vm.set_chart_window_s(60)
    assert window.peak_hold_check.isChecked()
    checked = window.weighting_group.checkedButton()
    assert checked is not None
    assert checked.text() == "C"
    assert window.window_combo.currentData() == 60


def test_refresh_does_not_block_ui_thread(qtbot: QtBot, window: MainWindow) -> None:
    """CLAUDE.md 6절: UI 스레드를 16 ms 이상 막지 않는다 (300 s 이력 기준)."""
    vm = window.view_model
    for i in range(3000):  # 300 s 분량 이력 (0.1 s 간격)
        t = i * 0.1
        vm.on_reading(
            LevelReading(t, 60 + 20 * math.sin(t), 60, 80, 40, 90, Weighting.Z, Response.FAST, t)
        )
    vm.set_chart_window_s(300)
    vm.set_peak_hold(True)
    vm.flush()
    worst = 0.0
    for _ in range(10):
        t0 = time.perf_counter()
        vm.changed.emit()
        window.repaint()
        worst = max(worst, time.perf_counter() - t0)
    assert worst < 0.016, f"최악 갱신 시간 {worst * 1000:.1f} ms"
