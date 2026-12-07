"""MeterViewModel (pytest-qt)."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import pytest
from pytestqt.qtbot import QtBot

from dbmeter.app.config import MeterSettings
from dbmeter.core.types import LevelReading, Response, Weighting
from dbmeter.ui.qt.viewmodels.meter_viewmodel import MeterViewModel, Zone


@dataclass
class FakeController:
    calls: list[tuple[str, tuple[object, ...]]] = field(default_factory=list)

    def start(self, weighting: Weighting, response: Response) -> None:
        self.calls.append(("start", (weighting, response)))

    def stop(self) -> None:
        self.calls.append(("stop", ()))

    def reset(self) -> None:
        self.calls.append(("reset", ()))

    def reconfigure(self, weighting: Weighting, response: Response) -> None:
        self.calls.append(("reconfigure", (weighting, response)))


def reading(
    t: float,
    spl: float,
    weighting: Weighting = Weighting.A,
    response: Response = Response.FAST,
    lmin: float = 40.0,
) -> LevelReading:
    return LevelReading(
        t=t,
        spl=spl,
        leq=spl - 1,
        lmax=spl + 2,
        lmin=lmin,
        peak=spl + 10,
        weighting=weighting,
        response=response,
        elapsed_s=t,
    )


@pytest.fixture
def ctrl() -> FakeController:
    return FakeController()


@pytest.fixture
def vm(qtbot: QtBot, ctrl: FakeController) -> MeterViewModel:
    return MeterViewModel(ctrl, MeterSettings(), auto_refresh=False)


def test_initial_state_shows_placeholders(vm: MeterViewModel) -> None:
    assert not vm.running
    assert math.isnan(vm.spl)
    assert vm.format_db(vm.spl) == "--.-"
    assert vm.unit_label == "dB(A)"


def test_start_stop_call_controller(vm: MeterViewModel, ctrl: FakeController) -> None:
    vm.toggle_running()
    assert vm.running
    vm.toggle_running()
    assert not vm.running
    assert [c[0] for c in ctrl.calls] == ["start", "stop"]
    assert ctrl.calls[0][1] == (Weighting.A, Response.FAST)


def test_changed_only_on_flush(qtbot: QtBot, vm: MeterViewModel) -> None:
    """UI 갱신은 flush(타이머) 시점에만, 변경이 있을 때만 일어난다."""
    emitted: list[int] = []
    vm.changed.connect(lambda: emitted.append(1))
    vm.on_reading(reading(0.1, 60.0))
    vm.on_reading(reading(0.2, 61.0))
    assert emitted == []
    vm.flush()
    vm.flush()
    assert emitted == [1]
    assert vm.spl == 61.0
    assert vm.leq == 60.0
    assert vm.peak == 71.0


def test_zone_thresholds_from_settings(vm: MeterViewModel) -> None:
    for spl, zone in ((60.0, Zone.SAFE), (70.0, Zone.WARN), (84.9, Zone.WARN), (85.0, Zone.DANGER)):
        vm.on_reading(reading(1.0, spl))
        assert vm.zone is zone


def test_display_floor_applied(vm: MeterViewModel) -> None:
    vm.on_reading(reading(1.0, 5.0, lmin=math.nan))
    assert vm.spl == vm.settings.display_floor_db
    assert math.isnan(vm.lmin)


def test_peak_hold_tracks_maximum(vm: MeterViewModel) -> None:
    vm.on_reading(reading(0.1, 60.0))
    vm.set_peak_hold(True)
    assert vm.held == 60.0
    vm.on_reading(reading(0.2, 80.0))
    vm.on_reading(reading(0.3, 65.0))
    assert vm.held == 80.0
    vm.set_peak_hold(False)
    assert math.isnan(vm.held)


def test_weighting_change_reconfigures_and_drops_stale(
    vm: MeterViewModel, ctrl: FakeController
) -> None:
    vm.start()
    vm.on_reading(reading(0.1, 60.0))
    vm.set_weighting(Weighting.C)
    assert ctrl.calls[-1] == ("reconfigure", (Weighting.C, Response.FAST))
    assert math.isnan(vm.spl)  # 이전 값 지움
    vm.on_reading(reading(0.2, 70.0, Weighting.A))  # 처리 스레드에 남은 이전 설정 값
    assert math.isnan(vm.spl)
    vm.on_reading(reading(0.3, 72.0, Weighting.C))
    assert vm.spl == 72.0
    assert vm.unit_label == "dB(C)"


def test_weighting_change_when_stopped_does_not_call_controller(
    vm: MeterViewModel, ctrl: FakeController
) -> None:
    vm.set_response(Response.SLOW)
    assert ctrl.calls == []
    vm.start()
    assert ctrl.calls[-1] == ("start", (Weighting.A, Response.SLOW))


def test_reset_clears_history(vm: MeterViewModel, ctrl: FakeController) -> None:
    vm.start()
    vm.on_reading(reading(0.1, 60.0))
    vm.reset()
    assert ctrl.calls[-1] == ("reset", ())
    assert math.isnan(vm.spl)
    x, _ = vm.chart_data()
    assert len(x) == 0


def test_chart_window(vm: MeterViewModel) -> None:
    for i in range(1, 1001):  # 0.1 s 간격 100 s
        vm.on_reading(reading(i * 0.1, 50.0 + (i % 10)))
    x, _ = vm.chart_data()
    assert x[-1] == 0.0
    assert x[0] >= -30.0
    assert len(x) == 301
    vm.set_chart_window_s(60)
    assert len(vm.chart_data()[0]) == 601
    with pytest.raises(ValueError, match="차트 구간"):
        vm.set_chart_window_s(45)


def test_history_bounded_by_settings(qtbot: QtBot, ctrl: FakeController) -> None:
    vm = MeterViewModel(ctrl, MeterSettings(history_s=10.0), auto_refresh=False)
    for i in range(500):
        vm.on_reading(reading(i * 0.1, 50.0))
    vm.set_chart_window_s(300)
    assert len(vm.chart_data()[0]) == 101


def test_error_stops_running(vm: MeterViewModel, qtbot: QtBot) -> None:
    vm.start()
    with qtbot.waitSignal(vm.error_occurred):
        vm.on_error("장치 없음")
    assert not vm.running
    assert vm.error == "장치 없음"
