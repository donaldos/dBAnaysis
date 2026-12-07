"""기록 화면 ViewModel: 세션 목록·상세·CSV 내보내기·삭제."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import numpy.typing as npt
from PySide6.QtCore import QObject, Signal, Slot

from dbmeter.dsp.statistics import EXCEEDANCE_PERCENTS, percentile_level
from dbmeter.storage.export import default_filename, export_csv
from dbmeter.storage.models import SecondSummary, SessionRecord
from dbmeter.storage.repository import SessionRepository
from dbmeter.ui.i18n import tr

Array = npt.NDArray[np.float64]


class HistoryViewModel(QObject):
    changed = Signal()
    message = Signal(str)
    error = Signal(str)

    def __init__(self, repository: SessionRepository, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._repo = repository
        self._sessions: list[SessionRecord] = []
        self._selected: SessionRecord | None = None
        self._summaries: list[SecondSummary] = []

    @property
    def sessions(self) -> list[SessionRecord]:
        return self._sessions

    @property
    def selected(self) -> SessionRecord | None:
        return self._selected

    @property
    def summaries(self) -> list[SecondSummary]:
        return self._summaries

    def chart_data(self) -> tuple[Array, Array, Array]:
        """(초, 1초 Leq, 1초 Lmax). 초는 각 구간의 끝 시각."""
        if not self._summaries:
            e = np.empty(0, dtype=np.float64)
            return e, e, e
        x = np.array([r.second + 1 for r in self._summaries], dtype=np.float64)
        leq = np.array([r.leq for r in self._summaries], dtype=np.float64)
        lmax = np.array([r.lmax for r in self._summaries], dtype=np.float64)
        return x, leq, lmax

    def exceedance_levels(self) -> tuple[float, float, float]:
        """선택한 세션의 (L10, L50, L90): 저장된 1초 Leq 기준 (측정 화면과 같은 정의)."""
        leq = [r.leq for r in self._summaries]
        l10, l50, l90 = (percentile_level(leq, n) for n in EXCEEDANCE_PERCENTS)
        return l10, l50, l90

    def suggested_filename(self) -> str:
        return default_filename(self._selected) if self._selected is not None else "dbmeter.csv"

    # ------------------------------------------------------------ 명령
    def refresh(self) -> None:
        selected_id = self._selected.id if self._selected is not None else None
        try:
            self._sessions = self._repo.list_sessions()
        except Exception as exc:
            self.error.emit(str(exc))
            return
        self._select(selected_id)
        self.changed.emit()

    def select(self, session_id: int | None) -> None:
        self._select(session_id)
        self.changed.emit()

    def delete_selected(self) -> None:
        if self._selected is None:
            return
        self._repo.delete_session(self._selected.id)
        self._selected = None
        self._summaries = []
        self.refresh()

    def export_selected(self, path: Path) -> None:
        if self._selected is None:
            return
        try:
            export_csv(self._selected, self._summaries, path)
        except OSError as exc:
            self.error.emit(str(exc))
            return
        self.message.emit(tr("hist.exported", path=path))

    @Slot(int)
    def on_session_saved(self, session_id: int) -> None:
        self.refresh()

    def _select(self, session_id: int | None) -> None:
        match = next((s for s in self._sessions if s.id == session_id), None)
        self._selected = match
        self._summaries = self._repo.get_summaries(match.id) if match is not None else []
