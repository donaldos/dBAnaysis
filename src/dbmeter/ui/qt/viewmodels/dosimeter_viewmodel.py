"""도시미터 ViewModel: 선택한 노출 기준의 노출량·TWA·예상치."""

from __future__ import annotations

import math

from PySide6.QtCore import QObject, Signal, Slot

from dbmeter.core.types import DoseReading, DoseResult, DoseStandard
from dbmeter.dsp.dosimeter import CRITERIA, ExposureCriterion
from dbmeter.ui.qt.viewmodels.meter_viewmodel import Zone
from dbmeter.ui.qt.viewmodels.preferences import PreferenceStore

# 노출량 색 구간 [가정]: 50 % 미만 안전, 100 % 미만 주의 (NIOSH 실무에서 50 %를 조치 수준으로 씀)
DOSE_WARN_PCT = 50.0
DOSE_DANGER_PCT = 100.0


class DosimeterViewModel(QObject):
    changed = Signal()

    def __init__(self, prefs: PreferenceStore, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._prefs = prefs
        self._standard = prefs.settings.dose_standard
        self._latest: DoseReading | None = None

    @Slot(object)
    def on_dose(self, reading: DoseReading) -> None:
        # 1초 주기라 UI 갱신 타이머 없이 바로 알린다
        self._latest = reading
        self.changed.emit()

    @Slot(bool)
    def on_running_changed(self, running: bool) -> None:
        if running:
            self.clear()

    @Slot()
    def clear(self) -> None:
        self._latest = None
        self.changed.emit()

    def set_standard(self, standard: DoseStandard) -> None:
        if standard is self._standard:
            return
        self._standard = standard
        self._prefs.set_preferences(dose_standard=standard)
        self.changed.emit()

    @property
    def standard(self) -> DoseStandard:
        return self._standard

    @property
    def criterion(self) -> ExposureCriterion:
        return CRITERIA[self._standard]

    @property
    def latest(self) -> DoseReading | None:
        return self._latest

    @property
    def result(self) -> DoseResult | None:
        return self._latest.result(self._standard) if self._latest is not None else None

    @property
    def zone(self) -> Zone:
        r = self.result
        if r is None or r.dose_pct < DOSE_WARN_PCT:
            return Zone.SAFE
        return Zone.WARN if r.dose_pct < DOSE_DANGER_PCT else Zone.DANGER


def format_duration(seconds: float) -> str:
    """'3시간 12분' 대신 언어 중립 형식: 03:12:05, 하루 이상은 '>24 h'."""
    if math.isnan(seconds):
        return "--:--:--"
    if math.isinf(seconds) or seconds >= 24 * 3600:
        return "> 24 h"
    s = round(seconds)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def format_pct(value: float) -> str:
    if math.isnan(value):
        return "--"
    if value >= 1000:
        return "> 999 %"
    return f"{value:.1f} %" if value >= 10 else f"{value:.2f} %"
