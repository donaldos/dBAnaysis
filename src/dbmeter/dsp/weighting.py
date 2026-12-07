"""주파수 가중치 A/C/Z 필터.

IEC 61672-1:2013 5.5 및 부속서 E(E.2~E.4)의 아날로그 원형을 쌍선형 변환으로 디지털화한다.
  - C: 영점 s=0 ×2, 극 f1 ×2, f4 ×2
  - A: C에 극 f2, f3과 영점 s=0 ×2를 추가
각 필터는 1 kHz에서 0 dB가 되도록 이득을 정규화한다.
"""

from __future__ import annotations

from functools import cache

import numpy as np
import numpy.typing as npt
from scipy import signal

from dbmeter.core.types import AudioBlock, Weighting

# IEC 61672-1:2013 부속서 E, 식 (E.1)~(E.4)의 극 주파수 (Hz)
F1_HZ = 20.598997
F2_HZ = 107.65265
F3_HZ = 737.86223
F4_HZ = 12194.217

NORMALIZE_FREQ_HZ = 1000.0


def _analog_zpk(weighting: Weighting) -> tuple[list[float], list[float], float]:
    """아날로그 원형의 (영점, 극, 이득). 극은 rad/s 단위의 음수 실수."""
    w1, w2, w3, w4 = (-2.0 * np.pi * f for f in (F1_HZ, F2_HZ, F3_HZ, F4_HZ))
    if weighting is Weighting.C:
        return [0.0, 0.0], [w1, w1, w4, w4], 1.0
    if weighting is Weighting.A:
        return [0.0, 0.0, 0.0, 0.0], [w1, w1, w2, w3, w4, w4], 1.0
    raise ValueError(f"아날로그 원형이 없는 가중치: {weighting}")


@cache
def design_sos(weighting: Weighting, sample_rate: int) -> npt.NDArray[np.float64]:
    """가중치 필터의 SOS 계수. Z 가중치에는 사용하지 않는다."""
    z, p, k = _analog_zpk(weighting)
    zd, pd, kd = signal.bilinear_zpk(np.asarray(z), np.asarray(p), k, fs=sample_rate)
    sos = signal.zpk2sos(zd, pd, kd)
    # 1 kHz에서 0 dB로 정규화
    _, h = signal.sosfreqz(sos, worN=[NORMALIZE_FREQ_HZ], fs=sample_rate)
    sos[0, :3] /= np.abs(h[0])
    sos.setflags(write=False)
    return sos


def frequency_response_db(
    weighting: Weighting, freqs_hz: npt.ArrayLike, sample_rate: int
) -> npt.NDArray[np.float64]:
    """디지털 가중치 필터의 크기 응답(dB)."""
    f = np.atleast_1d(np.asarray(freqs_hz, dtype=np.float64))
    if weighting is Weighting.Z:
        return np.zeros_like(f)
    _, h = signal.sosfreqz(design_sos(weighting, sample_rate), worN=f, fs=sample_rate)
    return np.asarray(20.0 * np.log10(np.maximum(np.abs(h), 1e-20)), dtype=np.float64)


class WeightingFilter:
    """Stage: 블록에 A/C/Z 가중치를 적용한다. 블록 경계에서 필터 상태를 이어간다."""

    def __init__(self, weighting: Weighting, sample_rate: int) -> None:
        self.weighting = weighting
        self.sample_rate = sample_rate
        self._sos: npt.NDArray[np.float64] | None = (
            # 캐시된 계수는 읽기 전용이고 sosfilt는 쓰기 가능 버퍼를 요구하므로 복사한다
            None if weighting is Weighting.Z else design_sos(weighting, sample_rate).copy()
        )
        self._zi: npt.NDArray[np.float64] | None = None
        self.reset()

    def reset(self) -> None:
        if self._sos is not None:
            self._zi = np.zeros((self._sos.shape[0], 2), dtype=np.float64)

    def process(self, block: AudioBlock) -> AudioBlock:
        if block.sample_rate != self.sample_rate:
            raise ValueError(
                f"샘플레이트 불일치: 필터 {self.sample_rate} Hz, 블록 {block.sample_rate} Hz"
            )
        if self._sos is None or self._zi is None:
            return block
        y, self._zi = signal.sosfilt(self._sos, block.samples.astype(np.float64), zi=self._zi)
        return AudioBlock(samples=y.astype(np.float32), sample_rate=block.sample_rate, t0=block.t0)
