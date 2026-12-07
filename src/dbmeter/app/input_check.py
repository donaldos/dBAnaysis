"""입력 신호 점검: 디지털 무음(샘플이 전부 0) 감지.

macOS·Windows는 마이크 권한이 없으면 오류 대신 0으로 채운 신호를 준다. 그러면 측정값이
조용한 방처럼 보여 사용자가 알아채기 어렵다. 실제 마이크·ADC는 열잡음 때문에 측정
간격(0.1 s) 동안 샘플이 모두 0일 수 없으므로, 일정 시간 이상 Peak가 사실상 0이면 알린다.
"""

from __future__ import annotations

import math
from collections.abc import Callable

from dbmeter.core.types import LevelReading

# 24-bit 양자화 최소 단계(약 -138 dBFS)보다 충분히 낮은 값. 이보다 작으면 샘플이 0이다.
SILENCE_DBFS = -150.0
SILENCE_HOLD_S = 2.0


class DigitalSilenceWatch:
    """Sink. 무음 상태가 바뀔 때 on_change(silent)를 호출한다 (처리 스레드에서 호출됨)."""

    def __init__(
        self,
        offset_db: float,
        on_change: Callable[[bool], None],
        *,
        hold_s: float = SILENCE_HOLD_S,
        threshold_dbfs: float = SILENCE_DBFS,
    ) -> None:
        self._threshold_db = offset_db + threshold_dbfs
        self._hold_s = hold_s
        self._on_change = on_change
        self._since_s: float | None = None
        self._silent = False

    @property
    def silent(self) -> bool:
        return self._silent

    def on_reading(self, reading: LevelReading) -> None:
        peak = reading.interval_peak
        if math.isnan(peak):
            return
        if peak >= self._threshold_db:
            self._since_s = None
            self._set(False)
            return
        t = reading.elapsed_s
        if self._since_s is None or t < self._since_s:  # 첫 무음 또는 리셋
            self._since_s = t
        if t - self._since_s >= self._hold_s:
            self._set(True)

    def _set(self, silent: bool) -> None:
        if silent != self._silent:
            self._silent = silent
            self._on_change(silent)
