"""기록 화면: 세션 목록 + 선택한 세션의 차트·통계 + 내보내기·삭제."""

from __future__ import annotations

import math
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from dbmeter.app.config import MeterSettings
from dbmeter.storage.models import SessionRecord
from dbmeter.ui.i18n import tr
from dbmeter.ui.qt.viewmodels.history_viewmodel import HistoryViewModel
from dbmeter.ui.qt.widgets.chart import SessionChart
from dbmeter.ui.qt.widgets.stat_card import StatCard

COLUMNS = ("ID", "hist.col.start", "hist.col.duration", "hist.col.weighting", "Leq", "Lmax",
           "hist.col.device", "hist.col.calibrated")  # fmt: skip


def _local(dt: datetime | None) -> str:
    return "" if dt is None else dt.astimezone().strftime("%Y-%m-%d %H:%M:%S")


def _db(v: float) -> str:
    return "--.-" if math.isnan(v) else f"{v:.1f}"


class HistoryPage(QWidget):
    def __init__(
        self, vm: HistoryViewModel, settings: MeterSettings, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._vm = vm

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels([tr(c) if "." in c else c for c in COLUMNS])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        self.table.itemSelectionChanged.connect(self._on_selection)

        self.refresh_button = QPushButton(tr("hist.refresh"))
        self.refresh_button.clicked.connect(vm.refresh)
        self.export_button = QPushButton(tr("hist.export"))
        self.export_button.clicked.connect(self._export)
        self.delete_button = QPushButton(tr("hist.delete"))
        self.delete_button.clicked.connect(self._delete)
        buttons = QHBoxLayout()
        buttons.addWidget(self.refresh_button)
        buttons.addStretch(1)
        buttons.addWidget(self.export_button)
        buttons.addWidget(self.delete_button)

        self.empty_label = QLabel(tr("hist.empty"))
        self.empty_label.setObjectName("dim")
        self.detail_label = QLabel()
        self.detail_label.setObjectName("dim")
        self.detail_label.setWordWrap(True)
        self.cards = {k: StatCard(k.capitalize() if k != "leq" else "Leq")
                      for k in ("leq", "lmax", "lmin", "peak")}  # fmt: skip
        self.cards.update({k: StatCard(k.upper()) for k in ("l10", "l50", "l90")})
        cards = QHBoxLayout()
        for c in self.cards.values():
            cards.addWidget(c)
        self.chart = SessionChart(vm, settings)

        detail = QWidget()
        detail_layout = QVBoxLayout(detail)
        detail_layout.setContentsMargins(0, 0, 0, 0)
        detail_layout.addWidget(self.detail_label)
        detail_layout.addLayout(cards)
        detail_layout.addWidget(self.chart, 1)

        top = QWidget()
        top_layout = QVBoxLayout(top)
        top_layout.setContentsMargins(0, 0, 0, 0)
        top_layout.addLayout(buttons)
        top_layout.addWidget(self.empty_label)
        top_layout.addWidget(self.table)

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(top)
        splitter.addWidget(detail)
        splitter.setSizes([300, 400])
        root = QVBoxLayout(self)
        root.addWidget(splitter)

        vm.changed.connect(self.refresh)
        self.refresh()

    def apply_style(self, settings: MeterSettings) -> None:
        self.chart.apply_style(settings)

    def refresh(self) -> None:
        vm = self._vm
        self._fill_table(vm.sessions)
        sel = vm.selected
        self.empty_label.setVisible(not vm.sessions)
        self.export_button.setEnabled(sel is not None)
        self.delete_button.setEnabled(sel is not None and sel.ended_at is not None)
        if sel is None:
            self.detail_label.setText("")
            for c in self.cards.values():
                c.set_value("--.-")
            return
        m = sel.meta
        self.detail_label.setText(
            f"#{sel.id}  "
            + tr(
                "hist.detail",
                start=_local(m.started_at),
                end=_local(sel.ended_at) or tr("hist.recording"),
                device=m.device_name,
                offset=m.offset_db,
                cal=" ✔" if m.calibrated else "",
            )
        )
        st = sel.stats
        for key in ("leq", "lmax", "lmin", "peak"):
            self.cards[key].set_value(_db(getattr(st, key)) if st is not None else "--.-")
        for key, value in zip(("l10", "l50", "l90"), vm.exceedance_levels(), strict=True):
            self.cards[key].set_value(_db(value))

    def _fill_table(self, sessions: list[SessionRecord]) -> None:
        self.table.blockSignals(True)
        self.table.setRowCount(len(sessions))
        selected_row = -1
        for row, r in enumerate(sessions):
            st = r.stats
            values = [
                str(r.id),
                _local(r.meta.started_at),
                time.strftime("%H:%M:%S", time.gmtime(st.duration_s))
                if st
                else tr("hist.recording"),
                f"{r.meta.weighting.value}/{r.meta.response.value[0].upper()}",
                _db(st.leq) if st else "",
                _db(st.lmax) if st else "",
                r.meta.device_name,
                "✔" if r.meta.calibrated else "",
            ]
            for col, text in enumerate(values):
                item = QTableWidgetItem(text)
                item.setData(Qt.ItemDataRole.UserRole, r.id)
                self.table.setItem(row, col, item)
            if self._vm.selected is not None and r.id == self._vm.selected.id:
                selected_row = row
        if selected_row >= 0:
            self.table.selectRow(selected_row)
        else:
            self.table.clearSelection()
        self.table.blockSignals(False)

    def _on_selection(self) -> None:
        items = self.table.selectedItems()
        self._vm.select(int(items[0].data(Qt.ItemDataRole.UserRole)) if items else None)

    def _export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, tr("hist.export"), self._vm.suggested_filename(), "CSV (*.csv)"
        )
        if path:
            self._vm.export_selected(Path(path))

    def _delete(self) -> None:
        sel = self._vm.selected
        if sel is None:
            return
        answer = QMessageBox.question(self, tr("hist.delete"), tr("hist.delete_confirm", id=sel.id))
        if answer == QMessageBox.StandardButton.Yes:
            self._vm.delete_selected()
