"""테스트·시연용 합성 신호와 메모리 기반 AudioSource.

레벨 규약: ``level_db``는 디지털 RMS 1.0 기준 dB이다(20·log10(rms)).
미터의 ``offset_db``를 더하면 dB SPL이 된다. 예) level_db=-26, offset_db=120 → 94 dB SPL.
"""

from __future__ import annotations

import math
import time
from collections.abc import Iterator

import numpy as np
import numpy.typing as npt

from dbmeter.core.types import AudioBlock

FloatArray = npt.NDArray[np.float32]


def _rms_from_db(level_db: float) -> float:
    return float(10.0 ** (level_db / 20.0))


def sine(
    freq_hz: float,
    level_db: float,
    duration_s: float,
    sample_rate: int,
    phase_rad: float = 0.0,
) -> FloatArray:
    """RMS가 level_db인 사인파."""
    n = round(duration_s * sample_rate)
    t = np.arange(n, dtype=np.float64) / sample_rate
    amp = _rms_from_db(level_db) * math.sqrt(2.0)
    return (amp * np.sin(2.0 * np.pi * freq_hz * t + phase_rad)).astype(np.float32)


def white_noise(level_db: float, duration_s: float, sample_rate: int, seed: int = 0) -> FloatArray:
    """RMS가 level_db인 가우시안 백색 잡음."""
    n = round(duration_s * sample_rate)
    x = np.random.default_rng(seed).standard_normal(n)
    x *= _rms_from_db(level_db) / np.sqrt(np.mean(x**2))
    return x.astype(np.float32)


def pink_noise(level_db: float, duration_s: float, sample_rate: int, seed: int = 0) -> FloatArray:
    """RMS가 level_db인 분홍 잡음 (주파수 영역에서 1/√f 성형)."""
    n = round(duration_s * sample_rate)
    spectrum = np.fft.rfft(np.random.default_rng(seed).standard_normal(n))
    freqs = np.fft.rfftfreq(n, d=1.0 / sample_rate)
    scale = np.ones_like(freqs)
    scale[1:] = 1.0 / np.sqrt(freqs[1:])
    scale[0] = 0.0  # DC 제거
    x = np.fft.irfft(spectrum * scale, n)
    x *= _rms_from_db(level_db) / np.sqrt(np.mean(x**2))
    return x.astype(np.float32)


def tone_burst(
    freq_hz: float,
    level_db: float,
    on_s: float,
    off_s: float,
    sample_rate: int,
    lead_s: float = 0.0,
) -> FloatArray:
    """[lead 무음] + [on 구간 사인] + [off 구간 무음]."""
    lead = np.zeros(round(lead_s * sample_rate), dtype=np.float32)
    tone = sine(freq_hz, level_db, on_s, sample_rate)
    tail = np.zeros(round(off_s * sample_rate), dtype=np.float32)
    return np.concatenate([lead, tone, tail])


class SyntheticSource:
    """메모리 배열을 고정 크기 블록으로 내보내는 AudioSource.

    realtime=True이면 블록 길이만큼 대기해 실제 장치처럼 동작한다(시연용).
    """

    def __init__(
        self,
        signal: FloatArray,
        sample_rate: int,
        block_size: int = 1024,
        *,
        realtime: bool = False,
        loop: bool = False,
        t0: float = 0.0,
    ) -> None:
        if block_size <= 0:
            raise ValueError("block_size는 양수여야 한다")
        self._signal = np.ascontiguousarray(signal, dtype=np.float32)
        self._sample_rate = sample_rate
        self._block_size = block_size
        self._realtime = realtime
        self._loop = loop
        self._t0 = t0
        self._closed = False

    @property
    def sample_rate(self) -> int:
        return self._sample_rate

    def blocks(self) -> Iterator[AudioBlock]:
        n_total = len(self._signal)
        if n_total == 0:
            return
        emitted = 0
        pos = 0
        start = time.monotonic()
        while not self._closed:
            end = min(pos + self._block_size, n_total)
            chunk = self._signal[pos:end]
            yield AudioBlock(
                samples=chunk,
                sample_rate=self._sample_rate,
                t0=self._t0 + emitted / self._sample_rate,
            )
            emitted += len(chunk)
            pos = end
            if pos >= n_total:
                if not self._loop:
                    return
                pos = 0
            if self._realtime:
                delay = start + emitted / self._sample_rate - time.monotonic()
                if delay > 0:
                    time.sleep(delay)

    def close(self) -> None:
        self._closed = True
