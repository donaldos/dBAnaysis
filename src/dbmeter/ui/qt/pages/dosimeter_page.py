"""도시미터 화면: 누적 노출량 %, TWA, 8시간 예상치, 100 %까지 남은 시간, 기준 선택."""

from __future__ import annotations

import math

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from dbmeter.core.types import DoseStandard
from dbmeter.ui.i18n import tr
from dbmeter.ui.qt import theme
from dbmeter.ui.qt.viewmodels.dosimeter_viewmodel import (
    DosimeterViewModel,
    format_duration,
    format_pct,
)
from dbmeter.ui.qt.widgets.stat_card import StatCard


def _db(v: float) -> str:
    return "--.-" if math.isnan(v) else f"{v:.1f}"


class DosimeterPage(QWidget):
    def __init__(self, vm: DosimeterViewModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._vm = vm
        self.standard_combo = QComboBox()
        for s in DoseStandard:
            self.standard_combo.addItem(tr(f"dose.{s.value}"), s)
        self.standard_combo.currentIndexChanged.connect(
            lambda i: vm.set_standard(self.standard_combo.itemData(i))
        )
        top = QHBoxLayout()
        top.addWidget(QLabel(tr("dose.standard")))
        top.addWidget(self.standard_combo)
        top.addStretch(1)

        self.dose_label = QLabel("--")
        self.dose_label.setObjectName("bigValue")
        self.dose_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dose_title = QLabel(tr("dose.dose"))
        dose_title.setObjectName("unit")
        dose_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(10)

        self.cards = {
            "twa": StatCard(tr("dose.twa")),
            "projected": StatCard(tr("dose.projected")),
            "remaining": StatCard(tr("dose.remaining")),
            "las": StatCard(tr("dose.las")),
            "laeq": StatCard(tr("dose.laeq")),
            "elapsed": StatCard(tr("dose.elapsed")),
        }
        grid = QGridLayout()
        grid.setSpacing(10)
        for i, card in enumerate(self.cards.values()):
            grid.addWidget(card, i // 3, i % 3)

        self.criterion_label = QLabel()
        self.criterion_label.setObjectName("dim")
        disclaimer = QLabel(tr("dose.disclaimer"))
        disclaimer.setObjectName("dim")
        disclaimer.setWordWrap(True)

        root = QVBoxLayout(self)
        root.addLayout(top)
        root.addStretch(1)
        root.addWidget(self.dose_label)
        root.addWidget(dose_title)
        root.addWidget(self.progress)
        root.addSpacing(12)
        root.addLayout(grid)
        root.addStretch(1)
        root.addWidget(self.criterion_label)
        root.addWidget(disclaimer)

        vm.changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        vm = self._vm
        idx = self.standard_combo.findData(vm.standard)
        if idx != self.standard_combo.currentIndex():
            self.standard_combo.blockSignals(True)
            self.standard_combo.setCurrentIndex(idx)
            self.standard_combo.blockSignals(False)
        c = vm.criterion
        self.criterion_label.setText(
            tr(
                "dose.criterion",
                lc=c.criterion_db,
                hours=c.criterion_time_s / 3600,
                q=c.exchange_rate_db,
                thr=c.threshold_db,
            )
        )
        r, latest = vm.result, vm.latest
        self.dose_label.setText(format_pct(r.dose_pct) if r is not None else "--")
        self.dose_label.setStyleSheet(f"color: {theme.current().zones[vm.zone]};")
        self.progress.setValue(min(100, round(r.dose_pct)) if r is not None else 0)
        self.cards["twa"].set_value(f"{_db(r.twa_db)} dBA" if r is not None else "--.-")
        self.cards["projected"].set_value(format_pct(r.projected_pct) if r is not None else "--")
        self.cards["remaining"].set_value(
            format_duration(r.remaining_s) if r is not None else "--:--:--"
        )
        self.cards["las"].set_value(_db(latest.las_db) if latest is not None else "--.-")
        self.cards["laeq"].set_value(_db(latest.laeq_db) if latest is not None else "--.-")
        self.cards["elapsed"].set_value(
            format_duration(latest.elapsed_s) if latest is not None else "00:00:00"
        )
