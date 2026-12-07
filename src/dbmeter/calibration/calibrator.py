"""보정 계산 (CLAUDE.md 5절).

- 자동 보정: 교정기 신호(94/114 dB SPL @ 1 kHz)를 N초 측정 → 보정량 = 기준값 − 측정값.
  측정 구간 표준편차가 0.2 dB를 넘으면 실패. [가정]
- 수동 보정: 기준 계측기 값을 입력해 보정량 계산.
- 보정량은 ±50 dB로 제한한다.
"""

from __future__ import annotations

import math
import threading
from dataclasses import dataclass
from enum import StrEnum

from dbmeter.calibration.profile import OFFSET_MAX_DB, OFFSET_MIN_DB
from dbmeter.core.errors import DbMeterError
from dbmeter.core.types import LevelReading

CALIBRATOR_LEVELS_DB: tuple[float, ...] = (94.0, 114.0)
MAX_CORRECTION_DB = 50.0
MAX_STDDEV_DB = 0.2  # [가정]
DEFAULT_DURATION_S = 5.0  # [가정]
DEFAULT_SETTLE_S = 1.0  # Fast 응답 안정화 + 교정기 장착 직후 흔들림 제외 [가정]


class CalibrationError(DbMeterError):
    """보정량이 허용 범위를 벗어남 등."""


def compute_offset(current_offset_db: float, measured_db: float, reference_db: float) -> float:
    """새 절대 오프셋 = 현재 오프셋 + (기준값 − 측정값). 보정량은 ±50 dB 이내."""
    if not (math.isfinite(measured_db) and math.isfinite(reference_db)):
        raise CalibrationError("측정값과 기준값은 유한한 수여야 한다")
    correction = reference_db - measured_db
    if abs(correction) > MAX_CORRECTION_DB:
        raise CalibrationError(
            f"보정량 {correction:+.1f} dB가 허용 범위 ±{MAX_CORRECTION_DB:.0f} dB를 벗어난다"
        )
    new_offset = current_offset_db + correction
    if not OFFSET_MIN_DB <= new_offset <= OFFSET_MAX_DB:
        raise CalibrationError(f"계산된 오프셋 {new_offset:.1f} dB가 허용 범위 밖이다")
    return new_offset


class AutoCalibrationState(StrEnum):
    SETTLING = "settling"
    MEASURING = "measuring"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class AutoCalibrationResult:
    succeeded: bool
    reference_db: float
    measured_db: float  # 측정 구간 에너지 평균 (현재 오프셋 기준)
    stddev_db: float
    correction_db: float
    new_offset_db: float  # 실패 시 NaN
    message: str


class AutoCalibrator:
    """Sink: 판독값을 받아 교정기 신호 레벨을 측정한다.

    처리 스레드에서 on_reading이 호출되고, UI 스레드는 state·progress·result를 읽는다.
    판독값은 보정 전(현재) 오프셋이 적용된 상태여야 한다.
    """

    def __init__(
        self,
        reference_db: float,
        current_offset_db: float,
        *,
        duration_s: float = DEFAULT_DURATION_S,
        settle_s: float = DEFAULT_SETTLE_S,
        max_stddev_db: float = MAX_STDDEV_DB,
    ) -> None:
        if duration_s <= 0:
            raise ValueError("duration_s는 양수여야 한다")
        self.reference_db = reference_db
        self.current_offset_db = current_offset_db
        self.duration_s = duration_s
        self.settle_s = settle_s
        self.max_stddev_db = max_stddev_db
        self._lock = threading.Lock()
        self._levels: list[float] = []
        self._measure_start_s: float | None = None
        self._last_elapsed_s = 0.0
        self._state = AutoCalibrationState.SETTLING
        self._result: AutoCalibrationResult | None = None
        self._done = threading.Event()

    # ---- Sink
    def on_reading(self, reading: LevelReading) -> None:
        with self._lock:
            if self._state in (AutoCalibrationState.SUCCEEDED, AutoCalibrationState.FAILED):
                return
            self._last_elapsed_s = reading.elapsed_s
            if reading.elapsed_s < self.settle_s:
                return
            if self._measure_start_s is None:
                self._measure_start_s = reading.elapsed_s
                self._state = AutoCalibrationState.MEASURING
            self._levels.append(reading.spl)
            if reading.elapsed_s - self._measure_start_s >= self.duration_s - 1e-9:
                self._finish()

    # ---- 상태 조회 (스레드 안전)
    @property
    def state(self) -> AutoCalibrationState:
        with self._lock:
            return self._state

    @property
    def progress(self) -> float:
        """0..1: 안정화 + 측정 전체 진행률."""
        with self._lock:
            total = self.settle_s + self.duration_s
            return min(1.0, self._last_elapsed_s / total) if total > 0 else 1.0

    @property
    def result(self) -> AutoCalibrationResult | None:
        with self._lock:
            return self._result

    def wait(self, timeout_s: float | None = None) -> bool:
        return self._done.wait(timeout_s)

    def fail(self, message: str) -> None:
        """외부 사유(장치 오류·취소 등)로 실패 처리한다."""
        with self._lock:
            if self._result is None:
                self._set_result(False, math.nan, math.nan, math.nan, message)

    # ---- 내부 (락 보유 상태에서 호출)
    def _finish(self) -> None:
        levels = self._levels
        energy = [10.0 ** (v / 10.0) for v in levels]
        measured = 10.0 * math.log10(sum(energy) / len(energy))
        mean = sum(levels) / len(levels)
        stddev = math.sqrt(sum((v - mean) ** 2 for v in levels) / len(levels))
        if stddev > self.max_stddev_db:
            self._set_result(
                False,
                measured,
                stddev,
                math.nan,
                f"신호가 불안정함: 표준편차 {stddev:.2f} dB > {self.max_stddev_db:.1f} dB. "
                "교정기 장착 상태와 주변 소음을 확인하라",
            )
            return
        try:
            new_offset = compute_offset(self.current_offset_db, measured, self.reference_db)
        except CalibrationError as exc:
            self._set_result(False, measured, stddev, math.nan, str(exc))
            return
        self._set_result(True, measured, stddev, new_offset, "보정 성공")

    def _set_result(
        self, ok: bool, measured: float, stddev: float, new_offset: float, message: str
    ) -> None:
        self._result = AutoCalibrationResult(
            succeeded=ok,
            reference_db=self.reference_db,
            measured_db=measured,
            stddev_db=stddev,
            correction_db=self.reference_db - measured if math.isfinite(measured) else math.nan,
            new_offset_db=new_offset,
            message=message,
        )
        self._state = AutoCalibrationState.SUCCEEDED if ok else AutoCalibrationState.FAILED
        self._done.set()
