"""보정·기록·설정 ViewModel (pytest-qt, 가짜 컨트롤러)."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from dbmeter.app.config import Language, MeterSettings, ThemeName
from dbmeter.app.services import MeasurementSetup
from dbmeter.calibration.calibrator import (
    AutoCalibrationResult,
    AutoCalibrator,
    CalibrationError,
    compute_offset,
)
from dbmeter.calibration.profile import CalibrationProfile, CalibrationReference, ReferenceKind
from dbmeter.capture.devices import InputDeviceInfo
from dbmeter.core.types import Response, Weighting
from dbmeter.storage.models import SecondSummary, SessionMeta, SessionStats
from dbmeter.storage.sqlite_repo import SqliteSessionRepository
from dbmeter.ui.i18n import set_language, tr
from dbmeter.ui.qt.viewmodels.calibration_viewmodel import AutoState, CalibrationViewModel
from dbmeter.ui.qt.viewmodels.history_viewmodel import HistoryViewModel
from dbmeter.ui.qt.viewmodels.meter_viewmodel import MeterViewModel
from dbmeter.ui.qt.viewmodels.settings_viewmodel import SettingsViewModel

T0 = datetime(2026, 12, 7, 5, 0, tzinfo=UTC)


def _setup(profile: CalibrationProfile | None = None, source: str = "device") -> MeasurementSetup:
    settings = MeterSettings(source=source)  # type: ignore[arg-type]
    if profile is not None:
        settings = settings.model_copy(update={"offset_db": profile.offset_db})
    return MeasurementSetup(settings, "WASAPI:mic", "mic", "Windows WASAPI", profile)


def _profile(offset: float) -> CalibrationProfile:
    return CalibrationProfile(
        device_id="WASAPI:mic",
        sample_rate=48_000,
        offset_db=offset,
        created_at=T0,
        reference=CalibrationReference(kind=ReferenceKind.CALIBRATOR, level_db=94.0),
    )


# ------------------------------------------------------------------ 보정 VM
@dataclass
class FakeCalController:
    setup: MeasurementSetup | None = field(default_factory=_setup)
    calls: list[tuple[str, object]] = field(default_factory=list)
    calibrator: AutoCalibrator | None = None

    def refresh_setup(self) -> MeasurementSetup | None:
        return self.setup

    def start_calibration(self, reference_db: float, duration_s: float) -> AutoCalibrator | None:
        self.calls.append(("start", (reference_db, duration_s)))
        if self.setup is None or not self.setup.is_device:
            return None
        self.calibrator = AutoCalibrator(reference_db, 120.0, duration_s=duration_s)
        return self.calibrator

    def cancel_calibration(self) -> None:
        self.calls.append(("cancel", None))

    def end_calibration(self) -> None:
        self.calls.append(("end", None))

    def save_calibration(
        self, offset_db: float, reference: CalibrationReference
    ) -> CalibrationProfile:
        self.calls.append(("save", (offset_db, reference)))
        return _profile(offset_db)

    def apply_manual_calibration(
        self, measured_db: float, reference: CalibrationReference
    ) -> CalibrationProfile:
        offset = compute_offset(120.0, measured_db, reference.level_db)
        self.calls.append(("manual", (measured_db, reference)))
        return _profile(offset)

    def reset_calibration(self) -> bool:
        self.calls.append(("reset", None))
        return True

    def export_calibration(self, path: Path) -> None:
        self.calls.append(("export", path))

    def import_calibration(self, path: Path) -> CalibrationProfile:
        self.calls.append(("import", path))
        return _profile(121.0)


def _result(ok: bool = True) -> AutoCalibrationResult:
    return AutoCalibrationResult(
        succeeded=ok,
        reference_db=94.0,
        measured_db=90.0,
        stddev_db=0.05,
        correction_db=4.0,
        new_offset_db=124.0 if ok else math.nan,
        message="보정 성공" if ok else "신호가 불안정함",
    )


@pytest.fixture
def cal(qtbot: QtBot) -> tuple[CalibrationViewModel, FakeCalController]:
    set_language(Language.KO)
    ctrl = FakeCalController()
    return CalibrationViewModel(ctrl, current_leq=lambda: 88.4), ctrl


def test_status_text(cal: tuple[CalibrationViewModel, FakeCalController]) -> None:
    vm, _ = cal
    assert "보정되지 않음" in vm.status_text()
    vm.on_setup(_setup(_profile(125.5)))
    assert "125.50" in vm.status_text()
    assert "교정기" in vm.status_text()
    vm.on_setup(_setup(source="synthetic"))
    assert not vm.can_calibrate
    assert vm.status_text() == tr("cal.not_device")


def test_auto_success_then_save(cal: tuple[CalibrationViewModel, FakeCalController]) -> None:
    vm, ctrl = cal
    vm.reference_db = 114.0
    vm.duration_s = 3.0
    vm.auto_description = "B&K 4231"
    vm.start_auto()
    assert vm.state is AutoState.RUNNING
    assert ctrl.calls[0] == ("start", (114.0, 3.0))
    vm.on_calibration_finished(_result(True))
    assert vm.state is AutoState.DONE
    assert "124.00" in vm.result_text()
    assert ("end", None) not in ctrl.calls  # 사용자가 저장/취소할 때까지 대기
    messages: list[str] = []
    vm.message.connect(messages.append)
    vm.save_auto()
    name, (offset, ref) = ctrl.calls[-2]  # type: ignore[misc]
    assert name == "save"
    assert offset == 124.0
    assert ref.kind is ReferenceKind.CALIBRATOR
    assert ref.description == "B&K 4231"
    assert ctrl.calls[-1] == ("end", None)
    assert vm.state is AutoState.IDLE
    assert messages
    assert "124.00" in messages[0]


def test_auto_failure_resumes_immediately(
    cal: tuple[CalibrationViewModel, FakeCalController],
) -> None:
    vm, ctrl = cal
    vm.start_auto()
    vm.on_calibration_finished(_result(False))
    assert vm.state is AutoState.DONE
    assert "실패" in vm.result_text()
    assert ctrl.calls[-1] == ("end", None)
    vm.save_auto()  # 실패 결과는 저장되지 않는다
    assert all(c[0] != "save" for c in ctrl.calls)


def test_auto_discard(cal: tuple[CalibrationViewModel, FakeCalController]) -> None:
    vm, ctrl = cal
    vm.start_auto()
    vm.on_calibration_finished(_result(True))
    vm.discard_auto()
    assert vm.state is AutoState.IDLE
    assert ctrl.calls[-1] == ("end", None)
    assert all(c[0] != "save" for c in ctrl.calls)


def test_auto_not_possible_without_device(
    cal: tuple[CalibrationViewModel, FakeCalController],
) -> None:
    vm, ctrl = cal
    ctrl.setup = _setup(source="synthetic")
    errors: list[str] = []
    vm.error.connect(errors.append)
    vm.start_auto()
    assert vm.state is AutoState.IDLE
    assert errors


def test_manual(cal: tuple[CalibrationViewModel, FakeCalController]) -> None:
    vm, ctrl = cal
    errors: list[str] = []
    vm.error.connect(errors.append)
    vm.apply_manual()  # 값 없음
    assert errors
    vm.fill_current_leq()
    assert vm.manual_measured_db == 88.4
    vm.manual_reference_db = 94.0
    vm.apply_manual()
    assert ctrl.calls[-1][0] == "manual"
    assert math.isnan(vm.manual_measured_db)  # 적용 후 입력값 초기화


def test_manual_out_of_range_reports_error(
    cal: tuple[CalibrationViewModel, FakeCalController],
) -> None:
    vm, _ = cal
    errors: list[str] = []
    vm.error.connect(errors.append)
    vm.manual_measured_db = 20.0
    vm.manual_reference_db = 94.0
    vm.apply_manual()
    assert errors
    assert "±50" in errors[0]
    with pytest.raises(CalibrationError):
        compute_offset(120.0, 20.0, 94.0)


def test_profile_actions(
    cal: tuple[CalibrationViewModel, FakeCalController], tmp_path: Path
) -> None:
    vm, ctrl = cal
    vm.export_profile(tmp_path / "p.json")
    vm.import_profile(tmp_path / "p.json")
    vm.reset_profile()
    assert [c[0] for c in ctrl.calls] == ["export", "import", "reset"]


# ------------------------------------------------------------------ 기록 VM
def _meta() -> SessionMeta:
    return SessionMeta(T0, "WASAPI:mic", "mic", 48_000, Weighting.A, Response.FAST, 120.0, False)


@pytest.fixture
def history(qtbot: QtBot, tmp_path: Path) -> tuple[HistoryViewModel, SqliteSessionRepository]:
    repo = SqliteSessionRepository(tmp_path / "s.db")
    return HistoryViewModel(repo), repo


def test_history_select_export_delete(
    history: tuple[HistoryViewModel, SqliteSessionRepository], tmp_path: Path
) -> None:
    vm, repo = history
    sid = repo.create_session(_meta())
    repo.add_summaries(sid, [SecondSummary(i, 60.0 + i, 62.0 + i, 58.0, 70.0) for i in range(5)])
    repo.finish_session(sid, T0, SessionStats(5.0, 62.0, 66.0, 58.0, 70.0))
    vm.refresh()
    assert [s.id for s in vm.sessions] == [sid]
    assert vm.selected is None
    vm.select(sid)
    assert vm.selected is not None
    x, leq, _lmax = vm.chart_data()
    assert list(x) == [1, 2, 3, 4, 5]
    assert leq[-1] == 64.0
    assert vm.suggested_filename().endswith("_A.csv")

    out = tmp_path / "out.csv"
    vm.export_selected(out)
    assert out.read_text("utf-8").startswith("elapsed_s,timestamp,LAeq_dB")

    vm.delete_selected()
    assert vm.sessions == []
    assert vm.selected is None


def test_history_refresh_keeps_selection_on_new_session(
    history: tuple[HistoryViewModel, SqliteSessionRepository],
) -> None:
    vm, repo = history
    a = repo.create_session(_meta())
    vm.refresh()
    vm.select(a)
    b = repo.create_session(_meta())
    vm.on_session_saved(b)
    assert len(vm.sessions) == 2
    assert vm.selected is not None
    assert vm.selected.id == a


# ------------------------------------------------------------------ 설정 VM
@dataclass
class FakeSettingsController:
    settings: MeterSettings = field(default_factory=MeterSettings)
    applied: list[MeterSettings] = field(default_factory=list)

    def list_devices(self) -> list[InputDeviceInfo]:
        return [InputDeviceInfo(18, "마이크 배열", "Windows WASAPI", 2, 48_000.0, True)]

    def apply_settings(self, new: MeterSettings) -> None:
        self.applied.append(new)
        self.settings = new


@pytest.fixture
def settings_vm(qtbot: QtBot) -> tuple[SettingsViewModel, FakeSettingsController]:
    set_language(Language.KO)
    ctrl = FakeSettingsController()
    return SettingsViewModel(ctrl, data_dir="D:/data"), ctrl


def test_settings_edit_and_save(
    settings_vm: tuple[SettingsViewModel, FakeSettingsController],
) -> None:
    vm, ctrl = settings_vm
    vm.refresh_devices()
    assert vm.devices[0][1] is None  # OS 기본 장치
    assert vm.devices[1] == ("마이크 배열 (Windows WASAPI)", "마이크 배열, Windows WASAPI")
    assert not vm.dirty
    vm.set_value("device", "마이크 배열, Windows WASAPI")
    vm.set_value("theme", ThemeName.LIGHT)
    vm.set_value("zone_warn_db", 65.0)
    assert vm.dirty
    messages: list[str] = []
    vm.message.connect(messages.append)
    assert vm.save()
    new = ctrl.applied[-1]
    assert new.device == "마이크 배열, Windows WASAPI"
    assert new.theme is ThemeName.LIGHT
    assert new.zone_warn_db == 65.0
    assert not vm.dirty
    assert messages == [tr("set.saved")]


def test_settings_validation_error(
    settings_vm: tuple[SettingsViewModel, FakeSettingsController],
) -> None:
    vm, ctrl = settings_vm
    errors: list[str] = []
    vm.error.connect(errors.append)
    vm.set_value("zone_warn_db", 95.0)  # > 위험 구간(85)
    assert not vm.save()
    assert errors
    assert ctrl.applied == []
    vm.revert()
    assert not vm.dirty


def test_settings_language_change_needs_restart(
    settings_vm: tuple[SettingsViewModel, FakeSettingsController],
) -> None:
    vm, _ = settings_vm
    messages: list[str] = []
    vm.message.connect(messages.append)
    vm.set_value("language", Language.EN)
    vm.save()
    assert messages == [tr("set.restart_language")]


def test_settings_unknown_device_value_is_listed(qtbot: QtBot) -> None:
    ctrl = FakeSettingsController(settings=MeterSettings(device=3))
    vm = SettingsViewModel(ctrl)
    assert (str(3), 3) in vm.devices


def test_settings_rejects_unknown_field(
    settings_vm: tuple[SettingsViewModel, FakeSettingsController],
) -> None:
    vm, _ = settings_vm
    with pytest.raises(KeyError):
        vm.set_value("offset_db", 100.0)


# ------------------------------------------------------------------ 측정 VM: 보정 상태
def test_meter_vm_calibration_banner_state(qtbot: QtBot) -> None:
    class Ctrl:
        def start(self, w: Weighting, r: Response) -> None: ...
        def stop(self) -> None: ...
        def reset(self) -> None: ...
        def reconfigure(self, w: Weighting, r: Response) -> None: ...

    vm = MeterViewModel(Ctrl(), MeterSettings(), auto_refresh=False)
    assert not vm.needs_calibration
    vm.on_setup(_setup())
    assert vm.needs_calibration
    assert "offset 120.0" in vm.source_label
    vm.on_setup(_setup(_profile(125.0)))
    assert not vm.needs_calibration
    vm.on_setup(_setup(source="synthetic"))
    assert not vm.needs_calibration


def test_meter_vm_running_changed_from_controller(qtbot: QtBot) -> None:
    class Ctrl:
        def start(self, w: Weighting, r: Response) -> None: ...
        def stop(self) -> None: ...
        def reset(self) -> None: ...
        def reconfigure(self, w: Weighting, r: Response) -> None: ...

    vm = MeterViewModel(Ctrl(), MeterSettings(), auto_refresh=False)
    vm.on_running_changed(True)
    assert vm.running
    vm.on_running_changed(False)
    assert not vm.running


def test_i18n_has_both_languages() -> None:
    set_language(Language.EN)
    assert tr("tab.meter") == "Meter"
    set_language(Language.KO)
    assert tr("tab.meter") == "측정"
    assert tr("no.such.key") == "no.such.key"
