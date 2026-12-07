"""주파수 분석: FFT 스펙트럼, IEC 61260-1 옥타브 밴드, 스펙트로그램용 로그 격자.

옥타브 밴드 (IEC 61260-1:2014):
- 옥타브 비 G = 10^(3/10) (base-10, 5.2), 기준 주파수 fr = 1000 Hz (5.3).
- 밴드 b가 홀수(1/1, 1/3)일 때 중심 주파수 fm = fr·G^(x/b) (5.4), 경계 fm·G^(±1/(2b)) (5.6).
- 공칭 중심 주파수는 부속서 E의 표기(20, 25, 31.5, …)를 쓴다.
- 1/3·1/1 옥타브 밴드 모두 각자의 Butterworth 대역 통과 필터(차수 2×FILTER_ORDER, 경계 -3 dB)로
  시간 영역에서 거른다. (1/3 밴드 셋을 합친 '합성 옥타브'는 중심 톤에서도 이웃 밴드 누설로
  +0.13 dB 오차가 생겨 쓰지 않는다.)
  필터 감쇠 특성의 61260-1 표 1(Class 1) 대조는 후속 과제로 남긴다.

FFT: Hann 창, 진폭 기준 정규화 P_k = 2|X_k|²/(Σw)² 이므로 빈 중심에 있는 사인파의 레벨이
그대로 나온다(빈 사이 주파수는 최대 -1.4 dB 스캘럽 손실). 프레임은 판독 주기마다
샘플 경계에서 만든다(블록 크기와 무관).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
from scipy import signal

from dbmeter.core.types import POWER_FLOOR, AudioBlock, Response, SpectrumFrame, Weighting
from dbmeter.dsp.time_weighting import TAU_S, _OnePole
from dbmeter.dsp.weighting import WeightingFilter

Array = npt.NDArray[np.float64]

OCTAVE_RATIO = 10.0 ** (3.0 / 10.0)  # IEC 61260-1 5.2
REFERENCE_HZ = 1000.0  # IEC 61260-1 5.3
# 1/3 옥타브 공칭 중심 주파수 (IEC 61260-1 부속서 E), x = -17 … 13
NOMINAL_THIRD_HZ: tuple[float, ...] = (
    20, 25, 31.5, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800,
    1000, 1250, 1600, 2000, 2500, 3150, 4000, 5000, 6300, 8000, 10000, 12500, 16000, 20000,
)  # fmt: skip
_FIRST_THIRD_X = -17
FILTER_ORDER = 3  # Butterworth 원형 차수 (대역 통과 필터는 6차)
# 상측 경계가 이 비율 × 나이퀴스트를 넘는 밴드는 만들지 않는다 (44.1 kHz에서 20 kHz 밴드 제외)
MAX_EDGE_RATIO = 0.95

DEFAULT_FFT_SIZE = 8192
LOG_BINS = 192
LOG_F_MIN_HZ = 20.0
LOG_F_MAX_HZ = 20_000.0
DOMINANT_RANGE_HZ = (20.0, 20_000.0)


def band_center_hz(x: int, bands_per_octave: int) -> float:
    """정확한 중심 주파수 fm = fr·G^(x/b) (b 홀수)."""
    return float(REFERENCE_HZ * OCTAVE_RATIO ** (x / bands_per_octave))


def band_edges_hz(center_hz: float, bands_per_octave: int) -> tuple[float, float]:
    half = OCTAVE_RATIO ** (1.0 / (2 * bands_per_octave))
    return center_hz / half, center_hz * half


@dataclass(frozen=True)
class OctaveBank:
    """샘플레이트에서 만들 수 있는 1/b 옥타브 밴드 필터."""

    bands_per_octave: int
    nominal_hz: tuple[float, ...]
    center_hz: tuple[float, ...]
    sos: tuple[Array, ...]


def design_octave_bank(
    sample_rate: int, bands_per_octave: int = 3, order: int = FILTER_ORDER
) -> OctaveBank:
    """1/3 옥타브: 20 Hz~20 kHz, 1/1 옥타브: 31.5 Hz~16 kHz (상측 경계가 나이퀴스트 근처면 제외)."""
    if bands_per_octave not in (1, 3):
        raise ValueError("1/1 또는 1/3 옥타브만 지원한다")
    nyquist = sample_rate / 2.0
    nominal: list[float] = []
    centers: list[float] = []
    sos: list[Array] = []
    for i, nom in enumerate(NOMINAL_THIRD_HZ):
        x3 = _FIRST_THIRD_X + i  # 1/3 옥타브 번호
        if bands_per_octave == 1 and x3 % 3 != 0:
            continue  # 1/1 옥타브 중심이 아님
        fm = band_center_hz(x3 // 3 if bands_per_octave == 1 else x3, bands_per_octave)
        f1, f2 = band_edges_hz(fm, bands_per_octave)
        if f2 >= MAX_EDGE_RATIO * nyquist:
            continue
        nominal.append(nom)
        centers.append(fm)
        sos.append(
            np.asarray(
                signal.butter(order, [f1, f2], btype="bandpass", fs=sample_rate, output="sos"),
                dtype=np.float64,
            )
        )
    return OctaveBank(bands_per_octave, tuple(nominal), tuple(centers), tuple(sos))


def _parse_corrections(corrections: Mapping[str, float]) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for key, value in corrections.items():
        try:
            f = float(key)
        except ValueError:
            continue
        if f > 0 and math.isfinite(value):
            out.append((f, float(value)))
    return sorted(out)


def band_correction_db(
    nominal_hz: float, corrections: list[tuple[float, float]], octave_nominal_hz: float | None
) -> float:
    """밴드 보정값: 같은 공칭 주파수가 있으면 그 값, 없으면 속한 옥타브 밴드의 값, 그 외 0."""
    for target in (nominal_hz, octave_nominal_hz):
        if target is None:
            continue
        for f, v in corrections:
            if abs(f - target) <= 0.005 * target:
                return v
    return 0.0


def octave_of_third(nominal_hz: float) -> float | None:
    """1/3 옥타브 밴드가 속한 1/1 옥타브의 공칭 주파수 (20 Hz 밴드는 없음)."""
    x3 = _FIRST_THIRD_X + NOMINAL_THIRD_HZ.index(nominal_hz)
    owner = 3 * round(x3 / 3) - _FIRST_THIRD_X
    return NOMINAL_THIRD_HZ[owner] if 0 <= owner < len(NOMINAL_THIRD_HZ) else None


def _to_db(power: Array, offset: Array | float) -> Array:
    return np.asarray(10.0 * np.log10(np.maximum(power, POWER_FLOOR)) + offset, dtype=np.float64)


class SpectrumAnalyzer:
    """블록을 받아 판독 주기마다 SpectrumFrame을 만든다. 블록 간 필터 상태를 보존한다."""

    def __init__(
        self,
        sample_rate: int,
        weighting: Weighting = Weighting.Z,
        response: Response = Response.FAST,
        *,
        offset_db: float = 0.0,
        frame_interval_s: float = 0.1,
        fft_size: int = DEFAULT_FFT_SIZE,
        band_corrections: Mapping[str, float] | None = None,
        log_bins: int = LOG_BINS,
    ) -> None:
        self.sample_rate = sample_rate
        self.weighting = weighting
        self.response = response
        self.offset_db = offset_db
        self._weighting_filter = WeightingFilter(weighting, sample_rate)
        self._thirds = design_octave_bank(sample_rate, 3)
        self._octaves = design_octave_bank(sample_rate, 1)
        # 두 밴드 묶음을 한 배열로 처리한다: [1/3 밴드…, 1/1 밴드…]
        self._sos = self._thirds.sos + self._octaves.sos
        self._n_thirds = len(self._thirds.sos)
        nb = len(self._sos)
        # Impulse는 밴드별 피크 검출 대신 Fast 시간 상수를 쓴다
        tau_s = TAU_S.get(response, TAU_S[Response.FAST])
        self._band_tw = _OnePole(tau_s, sample_rate, channels=nb)
        self._hop = max(1, round(frame_interval_s * sample_rate))
        self._avg_a = math.exp(-self._hop / (tau_s * sample_rate))

        self._n_fft = fft_size
        self._window = np.asarray(signal.get_window("hann", fft_size), dtype=np.float64)
        self._fft_norm = 2.0 / float(np.sum(self._window)) ** 2
        freqs = np.fft.rfftfreq(fft_size, 1.0 / sample_rate)
        freqs.setflags(write=False)
        self._freqs = freqs

        f_max = min(LOG_F_MAX_HZ, MAX_EDGE_RATIO * sample_rate / 2.0)
        edges = np.geomspace(LOG_F_MIN_HZ, f_max, log_bins + 1)
        log_freqs = np.sqrt(edges[:-1] * edges[1:])
        log_freqs.setflags(write=False)
        self._log_freqs = log_freqs
        self._log_lo = np.searchsorted(freqs, edges[:-1])
        self._log_hi = np.searchsorted(freqs, edges[1:])
        self._log_empty = self._log_hi <= self._log_lo
        self._dom_lo = int(np.searchsorted(freqs, DOMINANT_RANGE_HZ[0]))
        self._dom_hi = int(np.searchsorted(freqs, min(DOMINANT_RANGE_HZ[1], f_max)))

        # 밴드 보정 (보정 프로필 band_corrections, 공칭 주파수 문자열 → dB)
        corr = _parse_corrections(band_corrections or {})
        self._band_corr = np.array(
            [band_correction_db(nom, corr, octave_of_third(nom)) for nom in self._thirds.nominal_hz]
            + [band_correction_db(nom, corr, None) for nom in self._octaves.nominal_hz],
            dtype=np.float64,
        )
        if corr:
            fk = np.log10([f for f, _ in corr])
            ck = np.array([v for _, v in corr])
            self._fft_corr: Array | float = np.interp(np.log10(np.maximum(freqs, 1.0)), fk, ck)
            self._log_corr: Array | float = np.interp(np.log10(log_freqs), fk, ck)
        else:
            self._fft_corr = 0.0
            self._log_corr = 0.0
        self.reset()

    @property
    def thirds(self) -> OctaveBank:
        return self._thirds

    @property
    def octaves(self) -> OctaveBank:
        return self._octaves

    @property
    def freqs_hz(self) -> Array:
        return self._freqs

    def reset(self) -> None:
        self._weighting_filter.reset()
        self._zi = [np.zeros((s.shape[0], 2), dtype=np.float64) for s in self._sos]
        self._band_tw.reset()
        self._band_sum = np.zeros(len(self._sos), dtype=np.float64)
        self._buf = np.zeros(self._n_fft, dtype=np.float64)
        self._avg_power: Array | None = None
        self._n_total = 0
        self._next_frame_at = self._hop

    def process(self, block: AudioBlock) -> list[SpectrumFrame]:
        x = self._weighting_filter.process(block).samples.astype(np.float64)
        n = len(x)
        if n == 0:
            return []
        start = self._n_total
        end = start + n
        counts = np.arange(self._next_frame_at, end + 1, self._hop, dtype=np.int64)
        idx = counts - start - 1

        # 옥타브 밴드 (밴드마다 필터 하나; 샘플 루프 없음)
        y = np.empty((len(self._sos), n), dtype=np.float64)
        for k, sos in enumerate(self._sos):
            y[k], self._zi[k] = signal.sosfilt(sos, x, zi=self._zi[k])
        sq = y * y
        tw = self._band_tw.process(sq)
        if len(idx):
            band_ms = tw[:, idx]
            band_cum = np.cumsum(sq, axis=1)[:, idx] + self._band_sum[:, None]
        self._band_sum += sq.sum(axis=1)

        joined = np.concatenate((self._buf, x))
        frames = [
            self._frame(
                block.t0 + (i + 1) / block.sample_rate,
                int(c),
                joined[i + 1 : i + 1 + self._n_fft],
                band_ms[:, j],
                band_cum[:, j] / c,
            )
            for j, (c, i) in enumerate(zip(counts, idx, strict=True))
        ]
        self._buf = joined[-self._n_fft :]
        if len(counts):
            self._next_frame_at = int(counts[-1]) + self._hop
        self._n_total = end
        return frames

    def _frame(
        self, t: float, count: int, window: Array, band_ms: Array, band_mean: Array
    ) -> SpectrumFrame:
        off = self.offset_db
        spec = np.fft.rfft(window * self._window)
        power = (spec.real**2 + spec.imag**2) * self._fft_norm
        power[0] *= 0.5
        if self._n_fft % 2 == 0:
            power[-1] *= 0.5
        if self._avg_power is None:
            self._avg_power = power.copy()
        else:
            self._avg_power = self._avg_a * self._avg_power + (1.0 - self._avg_a) * power

        # 로그 격자: 격자 칸 안 FFT 빈의 평균 전력, 빈이 없으면(저주파) 보간
        csum = np.concatenate(([0.0], np.cumsum(power)))
        width = np.maximum(self._log_hi - self._log_lo, 1)
        log_power = (csum[self._log_hi] - csum[self._log_lo]) / width
        if self._log_empty.any():
            log_power[self._log_empty] = np.interp(
                self._log_freqs[self._log_empty], self._freqs, power
            )

        nt = self._n_thirds
        band_db = _to_db(band_ms, off + self._band_corr)
        band_leq_db = _to_db(band_mean, off + self._band_corr)
        dom_hz, dom_db = self._dominant(self._avg_power)

        return SpectrumFrame(
            t=t,
            elapsed_s=count / self.sample_rate,
            weighting=self.weighting,
            freqs_hz=self._freqs,
            fft_db=_to_db(power, off + self._fft_corr),
            fft_avg_db=_to_db(self._avg_power, off + self._fft_corr),
            log_freqs_hz=self._log_freqs,
            log_db=_to_db(log_power, off + self._log_corr),
            third_nominal_hz=self._thirds.nominal_hz,
            third_db=band_db[:nt],
            third_leq_db=band_leq_db[:nt],
            octave_nominal_hz=self._octaves.nominal_hz,
            octave_db=band_db[nt:],
            octave_leq_db=band_leq_db[nt:],
            dominant_hz=dom_hz,
            dominant_db=dom_db + self._fft_corr_at(dom_hz),
        )

    def _fft_corr_at(self, freq_hz: float) -> float:
        if not isinstance(self._fft_corr, np.ndarray) or not math.isfinite(freq_hz):
            return 0.0
        return float(np.interp(freq_hz, self._freqs, self._fft_corr))

    def _dominant(self, power: Array) -> tuple[float, float]:
        """최대 성분의 주파수와 레벨.

        Hann 창 3점 보간: 단일 사인이면 진폭 |X|로 빈 오프셋을 정확히 구한다
        δ = 2(|X[k+1]| − |X[k−1]|) / (|X[k−1]| + 2|X[k]| + |X[k+1]|).
        레벨은 그 오프셋에서의 Hann 커널 이득 sinc(δ)/(1−δ²)로 스캘럽 손실(최대 1.42 dB)을 보정한다.
        """
        seg = power[self._dom_lo : self._dom_hi]
        if seg.size == 0 or float(np.max(seg)) <= POWER_FLOOR:
            return math.nan, math.nan
        k = self._dom_lo + int(np.argmax(seg))
        df = self._freqs[1] - self._freqs[0]
        delta = 0.0
        if 0 < k < len(power) - 1:
            m_minus, m_peak, m_plus = (math.sqrt(float(power[j])) for j in (k - 1, k, k + 1))
            den = m_minus + 2.0 * m_peak + m_plus
            if den > 0:
                delta = min(0.5, max(-0.5, 2.0 * (m_plus - m_minus) / den))
        gain = float(np.sinc(delta)) / (1.0 - delta * delta)
        p = np.array([power[k] / (gain * gain)], dtype=np.float64)
        return float(self._freqs[k] + delta * df), float(_to_db(p, self.offset_db)[0])
