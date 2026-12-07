"""스펙트럼·스펙트로그램 ViewModel.

SpectrumFrame은 판독 주기(기본 10 Hz)로 들어오고, 화면 변경 알림은 UI 갱신 타이머에서만 낸다.
"""

from __future__ import annotations

import math
from enum import StrEnum

import numpy as np
import numpy.typing as npt
from PySide6.QtCore import QObject, QTimer, Signal, Slot

from dbmeter.app.config import MeterSettings
from dbmeter.core.types import SpectrumFrame
from dbmeter.ui.qt.viewmodels.preferences import PreferenceStore

Array = npt.NDArray[np.float64]

SPECTROGRAM_WINDOW_S = 30.0


class SpectrumMode(StrEnum):
    FFT = "fft"
    OCTAVE = "octave"


class _TimedViewModel(QObject):
    changed = Signal()

    def __init__(self, refresh_hz: float, auto_refresh: bool, parent: QObject | None) -> None:
        super().__init__(parent)
        self._dirty = False
        self._timer = QTimer(self)
        self._timer.setInterval(round(1000.0 / refresh_hz))
        self._timer.timeout.connect(self.flush)
        if auto_refresh:
            self._timer.start()

    def set_refresh_hz(self, refresh_hz: float) -> None:
        self._timer.setInterval(round(1000.0 / refresh_hz))

    @Slot()
    def flush(self) -> None:
        if self._dirty:
            self._dirty = False
            self.changed.emit()

    def _notify(self) -> None:
        self._dirty = False
        self.changed.emit()


class SpectrumViewModel(_TimedViewModel):
    def __init__(
        self,
        prefs: PreferenceStore,
        settings: MeterSettings,
        parent: QObject | None = None,
        *,
        auto_refresh: bool = True,
    ) -> None:
        super().__init__(settings.ui_refresh_hz, auto_refresh, parent)
        self._prefs = prefs
        self._settings = settings
        self._mode = SpectrumMode.OCTAVE
        self._fraction = prefs.settings.octave_fraction
        self._use_leq = False
        self._frame: SpectrumFrame | None = None

    # ------------------------------------------------------------ 입력
    @Slot(object)
    def on_spectrum(self, frame: SpectrumFrame) -> None:
        self._frame = frame
        self._dirty = True

    @Slot(bool)
    def on_running_changed(self, running: bool) -> None:
        if running:
            self.clear()

    @Slot()
    def clear(self) -> None:
        self._frame = None
        self._notify()

    def update_settings(self, settings: MeterSettings) -> None:
        self._settings = settings
        self.set_refresh_hz(settings.ui_refresh_hz)
        self._notify()

    # ------------------------------------------------------------ 명령
    def set_mode(self, mode: SpectrumMode, fraction: int | None = None) -> None:
        self._mode = mode
        if fraction is not None and fraction != self._fraction:
            self._fraction = fraction
            self._prefs.set_preferences(octave_fraction=fraction)
        self._notify()

    def set_use_leq(self, use_leq: bool) -> None:
        self._use_leq = use_leq
        self._notify()

    # ------------------------------------------------------------ 표시 속성
    @property
    def settings(self) -> MeterSettings:
        return self._settings

    @property
    def mode(self) -> SpectrumMode:
        return self._mode

    @property
    def fraction(self) -> int:
        return self._fraction

    @property
    def use_leq(self) -> bool:
        return self._use_leq

    @property
    def frame(self) -> SpectrumFrame | None:
        return self._frame

    @property
    def unit_label(self) -> str:
        w = self._frame.weighting.value if self._frame is not None else "Z"
        return f"dB({w})"

    @property
    def dominant(self) -> tuple[float, float]:
        """(주파수 Hz, 레벨 dB). 측정 전이거나 성분이 없으면 NaN."""
        f = self._frame
        if (
            f is None
            or math.isnan(f.dominant_hz)
            or f.dominant_db < self._settings.display_floor_db
        ):
            return math.nan, math.nan
        return f.dominant_hz, f.dominant_db

    def fft_data(self) -> tuple[Array, Array]:
        """(주파수, 평균 레벨). DC 제외, 표시 하한으로 자름."""
        f = self._frame
        if f is None:
            e = np.empty(0, dtype=np.float64)
            return e, e
        return f.freqs_hz[1:], np.maximum(f.fft_avg_db[1:], self._settings.display_floor_db)

    def band_data(self) -> tuple[tuple[float, ...], Array]:
        """(공칭 중심 주파수, 레벨). 1/3 또는 1/1, 순간 또는 Leq."""
        f = self._frame
        if f is None:
            return (), np.empty(0, dtype=np.float64)
        if self._fraction == 1:
            nominal, values = (
                f.octave_nominal_hz,
                (f.octave_leq_db if self._use_leq else f.octave_db),
            )
        else:
            nominal, values = f.third_nominal_hz, (f.third_leq_db if self._use_leq else f.third_db)
        return nominal, np.maximum(values, self._settings.display_floor_db)


def format_hz(freq_hz: float) -> str:
    if math.isnan(freq_hz):
        return "--"
    if freq_hz >= 1000:
        return f"{freq_hz / 1000:.2f} kHz"
    return f"{freq_hz:.0f} Hz" if freq_hz >= 100 else f"{freq_hz:.1f} Hz"


def band_label(nominal_hz: float) -> str:
    if nominal_hz >= 1000:
        k = nominal_hz / 1000
        return f"{k:g}k"
    return f"{nominal_hz:g}"


class SpectrogramViewModel(_TimedViewModel):
    """최근 SPECTROGRAM_WINDOW_S초의 로그 주파수 스펙트럼 (시간 × 주파수)."""

    def __init__(
        self,
        settings: MeterSettings,
        parent: QObject | None = None,
        *,
        auto_refresh: bool = True,
        window_s: float = SPECTROGRAM_WINDOW_S,
    ) -> None:
        super().__init__(settings.ui_refresh_hz, auto_refresh, parent)
        self._settings = settings
        self.window_s = window_s
        self._rows = max(1, round(window_s / settings.reading_interval_s))
        self._image: Array | None = None
        self._freqs: Array | None = None
        self._next = 0
        self._count = 0
        self._weighting = "Z"

    @Slot(object)
    def on_spectrum(self, frame: SpectrumFrame) -> None:
        if self._image is None or self._image.shape[1] != frame.log_db.size:
            self._allocate(frame.log_db.size)
        assert self._image is not None
        self._freqs = frame.log_freqs_hz
        self._weighting = frame.weighting.value
        self._image[self._next] = frame.log_db
        self._next = (self._next + 1) % self._rows
        self._count = min(self._count + 1, self._rows)
        self._dirty = True

    @Slot(bool)
    def on_running_changed(self, running: bool) -> None:
        if running:
            self.clear()

    @Slot()
    def clear(self) -> None:
        if self._image is not None:
            self._image.fill(self.floor_db)
        self._next = 0
        self._count = 0
        self._notify()

    def update_settings(self, settings: MeterSettings) -> None:
        self._settings = settings
        self.set_refresh_hz(settings.ui_refresh_hz)
        self._notify()

    def _allocate(self, bins: int) -> None:
        self._image = np.full((self._rows, bins), self.floor_db, dtype=np.float64)
        self._next = 0
        self._count = 0

    @property
    def floor_db(self) -> float:
        return self._settings.display_floor_db

    @property
    def levels(self) -> tuple[float, float]:
        """색 범위 (dB). 빈별 레벨은 전체 레벨보다 낮으므로 표시 하한부터 70 dB 폭."""
        return self.floor_db, self.floor_db + 70.0

    @property
    def unit_label(self) -> str:
        return f"dB({self._weighting})"

    @property
    def frequencies_hz(self) -> Array | None:
        return self._freqs

    @property
    def frames(self) -> int:
        return self._count

    def image(self) -> Array | None:
        """(시간: 오래된 것 → 최근, 주파수: 낮음 → 높음) 배열 사본."""
        if self._image is None:
            return None
        return np.roll(self._image, -self._next, axis=0)
