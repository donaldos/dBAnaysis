"""Phase 3 분석: 통계 레벨, 스펙트럼·옥타브 밴드, 도시미터, 임계치 알림."""

from __future__ import annotations

import math

import numpy as np
import pytest
from scipy import signal

from dbmeter.app.alerts import AlertConfig, AlertEvent, LevelAlertMonitor
from dbmeter.capture.synthetic_source import pink_noise, sine
from dbmeter.core.types import AudioBlock, DoseStandard, LevelReading, Response, Weighting
from dbmeter.dsp.dosimeter import NIOSH, OSHA, NoiseDosimeter, summarize
from dbmeter.dsp.metrics import LevelMeter
from dbmeter.dsp.spectrum import (
    NOMINAL_THIRD_HZ,
    SpectrumAnalyzer,
    band_center_hz,
    band_edges_hz,
    design_octave_bank,
    octave_of_third,
)
from dbmeter.dsp.statistics import StatisticalLevels, percentile_level

OFFSET = 120.0
FS = 48_000


def _blocks(x: np.ndarray, block: int, fs: int = FS) -> list[AudioBlock]:
    x32 = np.asarray(x, dtype=np.float32)
    return [AudioBlock(x32[i : i + block], fs, i / fs) for i in range(0, len(x32), block)]


def _db_to_dbfs(level_db: float) -> float:
    return level_db - OFFSET


# ------------------------------------------------------------------ 통계 레벨
def test_percentile_nearest_rank() -> None:
    levels = np.arange(1, 101, dtype=np.float64)  # 1..100 dB, 1초씩
    assert percentile_level(levels, 10) == 90.0
    assert percentile_level(levels, 50) == 50.0
    assert percentile_level(levels, 90) == 10.0
    assert math.isnan(percentile_level([], 10))


def test_histogram_matches_exact_percentiles() -> None:
    rng = np.random.default_rng(4)
    levels = rng.uniform(-60, -20, 500)
    st = StatisticalLevels(FS)
    st.add(levels)
    for got, n in zip(st.levels(0.0), (10, 50, 90), strict=True):
        assert got == pytest.approx(percentile_level(levels, n), abs=0.06)


def test_meter_l10_l50_l90_from_one_second_leq() -> None:
    """1초씩 레벨을 바꾼 사인파 → 1초 Leq 분포의 L10/L50/L90."""
    levels = [60.0, 62.0, 64.0, 66.0, 68.0, 70.0, 72.0, 74.0, 76.0, 78.0]
    x = np.concatenate([sine(1000.0, _db_to_dbfs(lv), 1.0, FS) for lv in levels])
    meter = LevelMeter(Weighting.Z, Response.FAST, FS, offset_db=OFFSET)
    readings = [r for b in _blocks(x, 1024) for r in meter.process(b)]
    assert math.isnan(readings[0].l50)  # 첫 1초 전
    last = readings[-1]
    # nearest-rank: L10 = 9번째(76), L50 = 5번째(68), L90 = 1번째(60). 구간 경계 과도 응답 ±0.1
    assert last.l10 == pytest.approx(76.0, abs=0.1)
    assert last.l50 == pytest.approx(68.0, abs=0.1)
    assert last.l90 == pytest.approx(60.0, abs=0.1)


@pytest.mark.parametrize("block", [256, 1000, 4800, 8192])
def test_statistics_block_size_independent(block: int) -> None:
    x = pink_noise(_db_to_dbfs(65.0), 6.0, FS) * np.repeat(
        np.random.default_rng(5).uniform(0.3, 1.5, 6), FS
    )
    ref = LevelMeter(Weighting.A, Response.FAST, FS, offset_db=OFFSET)
    want = [(r.l10, r.l50, r.l90) for b in _blocks(x, 1024) for r in ref.process(b)]
    meter = LevelMeter(Weighting.A, Response.FAST, FS, offset_db=OFFSET)
    got = [(r.l10, r.l50, r.l90) for b in _blocks(x, block) for r in meter.process(b)]
    np.testing.assert_allclose(np.array(got), np.array(want), atol=1e-9)


def test_impulse_meter_reads_steady_tone() -> None:
    meter = LevelMeter(Weighting.A, Response.IMPULSE, FS, offset_db=OFFSET)
    x = sine(1000.0, _db_to_dbfs(94.0), 2.0, FS)
    readings = [r for b in _blocks(x, 1024) for r in meter.process(b)]
    assert readings[-1].spl == pytest.approx(94.0, abs=0.05)
    assert readings[-1].response is Response.IMPULSE


# ------------------------------------------------------------------ 옥타브 밴드
def test_band_centers_follow_iec_61260() -> None:
    assert band_center_hz(0, 3) == 1000.0
    assert band_center_hz(1, 3) == pytest.approx(1258.925, rel=1e-6)
    assert band_center_hz(-15, 3) == pytest.approx(31.623, rel=1e-4)
    f1, f2 = band_edges_hz(1000.0, 1)
    assert f2 / f1 == pytest.approx(10**0.3)
    # 공칭값과 정확한 값의 차이는 부속서 E 반올림 범위 안
    for i, nominal in enumerate(NOMINAL_THIRD_HZ):
        assert band_center_hz(i - 17, 3) == pytest.approx(nominal, rel=0.03)


@pytest.mark.parametrize("fs", [48_000, 44_100])
@pytest.mark.parametrize(("b", "away_db"), [(3, -45.0), (1, -19.0)])
def test_filter_bank_center_and_edges(fs: int, b: int, away_db: float) -> None:
    bank = design_octave_bank(fs, b)
    for fm, sos in zip(bank.center_hz, bank.sos, strict=True):
        f1, f2 = band_edges_hz(fm, b)
        _, h = signal.sosfreqz(sos, worN=[fm, f1, f2], fs=fs)
        g = 20 * np.log10(np.abs(h))
        assert g[0] == pytest.approx(0.0, abs=0.02)  # 16 kHz 옥타브 @48k: -0.016 dB
        assert g[1] == pytest.approx(-3.01, abs=0.02)
        assert g[2] == pytest.approx(-3.01, abs=0.02)
        if fm * 2 < 0.25 * fs:
            # 한 옥타브 떨어진 주파수 감쇠. Butterworth 원형 3차 이론값 10·log10(1 + Ω'^6),
            # Ω' = (2 - 1/2)/(G^(1/2b) - G^(-1/2b)): 1/3 옥타브 48.8 dB, 1/1 옥타브 19.6 dB.
            # 나이퀴스트 근처 밴드는 쌍선형 변환으로 모양이 달라져(8 kHz 옥타브 @44.1k: 18 dB) 제외
            _, h2 = signal.sosfreqz(sos, worN=[fm * 2, fm / 2], fs=fs)
            assert np.all(20 * np.log10(np.abs(h2)) < away_db)


def test_bank_ranges() -> None:
    t48, t44 = design_octave_bank(48_000, 3), design_octave_bank(44_100, 3)
    o48, o44 = design_octave_bank(48_000, 1), design_octave_bank(44_100, 1)
    assert t48.nominal_hz[0] == 20
    assert t48.nominal_hz[-1] == 20000
    assert len(t48.nominal_hz) == 31
    assert t44.nominal_hz[-1] == 16000  # 20 kHz 밴드 상측 경계가 나이퀴스트에 너무 가까움
    assert o48.nominal_hz == (31.5, 63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)
    assert o48.center_hz[5] == 1000.0
    assert 16000 not in o44.nominal_hz
    assert octave_of_third(800) == 1000
    assert octave_of_third(1250) == 1000
    assert octave_of_third(20000) == 16000
    assert octave_of_third(20) is None


def _analyze(x: np.ndarray, block: int = 1024, **kw: object) -> list:  # type: ignore[type-arg]
    an = SpectrumAnalyzer(FS, offset_db=OFFSET, **kw)  # type: ignore[arg-type]
    return [f for b in _blocks(x, block) for f in an.process(b)]


def test_tone_in_third_octave_band() -> None:
    frames = _analyze(sine(1000.0, _db_to_dbfs(94.0), 3.0, FS))
    f = frames[-1]
    k = f.third_nominal_hz.index(1000)
    assert f.third_db[k] == pytest.approx(94.0, abs=0.05)
    assert f.third_leq_db[k] == pytest.approx(94.0, abs=0.1)
    assert f.third_db[k - 3] < 94.0 - 40  # 한 옥타브 아래 밴드
    o = f.octave_nominal_hz.index(1000)
    assert f.octave_db[o] == pytest.approx(94.0, abs=0.05)


def test_band_sum_matches_broadband_for_pink_noise() -> None:
    """분홍 잡음: 1/3 밴드 에너지 합 ≈ 전체 레벨 (밴드 겹침 오차 < 0.5 dB)."""
    x = pink_noise(_db_to_dbfs(70.0), 6.0, FS, seed=7)
    f = _analyze(x)[-1]
    total = 10 * np.log10(np.sum(10 ** (f.third_leq_db / 10)))
    hp = signal.butter(4, [22.4, 22_390], btype="bandpass", fs=FS, output="sos")
    xb = signal.sosfilt(hp, x)[FS:]
    ref = 10 * np.log10(np.mean(xb**2)) + OFFSET
    assert total == pytest.approx(ref, abs=0.5)
    octave_total = 10 * np.log10(np.sum(10 ** (f.octave_leq_db / 10)))
    assert octave_total == pytest.approx(total, abs=0.3)  # 1/1 옥타브에는 20 Hz 밴드가 없음
    # 1/1 옥타브 하나 ≈ 그 안의 1/3 밴드 셋의 합
    k = f.third_nominal_hz.index(1000)
    trio = 10 * np.log10(np.sum(10 ** (f.third_leq_db[k - 1 : k + 2] / 10)))
    assert f.octave_leq_db[f.octave_nominal_hz.index(1000)] == pytest.approx(trio, abs=0.3)


def test_fft_level_and_dominant_frequency() -> None:
    freq = FS / 8192 * 171  # 빈 중심 (1001.95 Hz)
    f = _analyze(sine(freq, _db_to_dbfs(80.0), 2.0, FS))[-1]
    k = int(np.argmax(f.fft_db))
    assert f.freqs_hz[k] == pytest.approx(freq)
    assert f.fft_db[k] == pytest.approx(80.0, abs=0.05)
    assert f.dominant_hz == pytest.approx(freq, abs=0.1)
    assert f.dominant_db == pytest.approx(80.0, abs=0.05)

    # 빈 사이 성분: 보간으로 주파수를, Hann 스캘럽 손실(최대 1.42 dB)을 보정해 레벨을 맞춘다
    for freq_off in (1234.5, 1000.0, FS / 8192 * 170.5):
        off_bin = _analyze(sine(freq_off, _db_to_dbfs(80.0), 2.0, FS))[-1]
        assert off_bin.dominant_hz == pytest.approx(freq_off, abs=0.1)
        assert off_bin.dominant_db == pytest.approx(80.0, abs=0.1)


def test_log_grid_and_frame_timing() -> None:
    frames = _analyze(sine(500.0, _db_to_dbfs(70.0), 1.0, FS), block=777)
    assert len(frames) == 10  # 0.1 s마다, 블록 크기와 무관
    assert frames[0].elapsed_s == pytest.approx(0.1)
    f = frames[-1]
    assert f.log_db.shape == f.log_freqs_hz.shape
    assert np.all(np.isfinite(f.log_db))
    peak = f.log_freqs_hz[int(np.argmax(f.log_db))]
    assert 450 < peak < 560
    assert not f.freqs_hz.flags.writeable


@pytest.mark.parametrize("block", [256, 1000, 8192])
def test_spectrum_block_size_independent(block: int) -> None:
    x = pink_noise(_db_to_dbfs(65.0), 2.0, FS, seed=9)
    want = _analyze(x, 1024, weighting=Weighting.A)
    got = _analyze(x, block, weighting=Weighting.A)
    assert len(got) == len(want)
    for a, b in zip(got, want, strict=True):
        np.testing.assert_allclose(a.third_db, b.third_db, atol=1e-4)
        np.testing.assert_allclose(a.fft_db, b.fft_db, atol=1e-4)
        assert a.t == pytest.approx(b.t)


def test_band_corrections_applied() -> None:
    x = sine(1000.0, _db_to_dbfs(94.0), 2.0, FS)
    plain = _analyze(x)[-1]
    corrected = _analyze(x, band_corrections={"1000": 2.0, "250": -1.5, "bad": 9.0})[-1]
    k = plain.third_nominal_hz.index(1000)
    assert corrected.third_db[k] - plain.third_db[k] == pytest.approx(2.0)
    # 1/3 밴드 보정이 없으면 속한 옥타브(1 kHz)의 값을 쓴다
    k800 = plain.third_nominal_hz.index(800)
    assert corrected.third_db[k800] - plain.third_db[k800] == pytest.approx(2.0)
    k200 = plain.third_nominal_hz.index(200)
    assert corrected.third_db[k200] - plain.third_db[k200] == pytest.approx(-1.5)
    assert corrected.dominant_db - plain.dominant_db == pytest.approx(2.0, abs=0.01)


def test_spectrum_analyzer_is_fast_enough() -> None:
    """실시간 여유: 1초 분량을 0.4초 안에 처리 (부하 변동을 줄이려 3회 중 최솟값)."""
    import time

    x = pink_noise(-30.0, 1.0, FS)
    an = SpectrumAnalyzer(FS)
    blocks = _blocks(x, 1024)
    an.process(blocks[0])
    elapsed: list[float] = []
    for _ in range(3):
        t0 = time.perf_counter()
        for b in blocks:
            an.process(b)
        elapsed.append(time.perf_counter() - t0)
    assert min(elapsed) < 0.4


# ------------------------------------------------------------------ 도시미터
def test_criteria_allowed_times() -> None:
    hour = 3600.0
    assert NIOSH.allowed_time_s(85) == pytest.approx(8 * hour)
    assert NIOSH.allowed_time_s(88) == pytest.approx(4 * hour)
    assert NIOSH.allowed_time_s(100) == pytest.approx(15 * 60, rel=1e-6)
    assert OSHA.allowed_time_s(90) == pytest.approx(8 * hour)
    assert OSHA.allowed_time_s(95) == pytest.approx(4 * hour)
    assert OSHA.allowed_time_s(115) == pytest.approx(0.25 * hour)  # 29 CFR 1910.95 표 G-16
    assert NIOSH.twa_db(100) == pytest.approx(85.0)
    # q/log10(2)·log10(2) = q 이므로 노출량 2배 → 정확히 +3 dB
    assert NIOSH.twa_db(200) == pytest.approx(88.0)
    assert OSHA.twa_db(50) == pytest.approx(85.0, abs=0.01)


def test_summary_projection_and_remaining() -> None:
    r = summarize(NIOSH, 25.0, 2 * 3600.0)
    assert r.projected_pct == pytest.approx(100.0)
    assert r.remaining_s == pytest.approx(6 * 3600.0)
    assert summarize(NIOSH, 0.0, 10.0).remaining_s == math.inf
    assert summarize(NIOSH, 120.0, 10.0).remaining_s == 0.0


@pytest.mark.parametrize(
    ("level_db", "niosh_pct", "osha_pct"),
    [
        (85.0, 60 / 28_800 * 100, 0.0),  # OSHA 문턱(90) 미만
        (95.0, 60 / (28_800 / 2 ** (10 / 3)) * 100, 60 / 14_400 * 100),
        (75.0, 0.0, 0.0),  # NIOSH 문턱(80) 미만
    ],
)
def test_dose_for_steady_tone(level_db: float, niosh_pct: float, osha_pct: float) -> None:
    """1 kHz(A 가중 0 dB)를 60초 → 노출량. Slow 초기 상승분은 0.2 % 안쪽."""
    x = sine(1000.0, _db_to_dbfs(level_db), 60.0, FS)
    dosimeter = NoiseDosimeter(FS, offset_db=OFFSET)
    readings = [d for b in _blocks(x, 4800) for d in dosimeter.process(b)]
    assert len(readings) == 60
    last = readings[-1]
    assert last.las_db == pytest.approx(level_db, abs=0.05)
    assert last.laeq_db == pytest.approx(level_db, abs=0.05)
    assert last.result(DoseStandard.NIOSH).dose_pct == pytest.approx(niosh_pct, rel=0.02)
    assert last.result(DoseStandard.OSHA).dose_pct == pytest.approx(osha_pct, rel=0.02)


def test_dosimeter_ignores_frequency_weighting_choice() -> None:
    """도시미터는 A 가중: 100 Hz(A -19.1 dB)는 그만큼 낮게 센다."""
    x = sine(100.0, _db_to_dbfs(100.0), 10.0, FS)
    dosimeter = NoiseDosimeter(FS, offset_db=OFFSET)
    last = [d for b in _blocks(x, 4800) for d in dosimeter.process(b)][-1]
    assert last.las_db == pytest.approx(100.0 - 19.1, abs=0.1)


# ------------------------------------------------------------------ 알림
def _r(t: float, spl: float) -> LevelReading:
    return LevelReading(t, spl, spl, spl, spl, spl, Weighting.A, Response.FAST, t)


def test_alert_hold_and_hysteresis() -> None:
    events: list[AlertEvent] = []
    m = LevelAlertMonitor(AlertConfig(True, 85.0, hold_s=0.5), events.append)
    for i in range(1, 5):
        m.on_reading(_r(i * 0.1, 90.0))  # 0.1~0.4 s
    assert events == []
    m.on_reading(_r(0.5, 80.0))  # 내려감 → 유지 시간 리셋
    for i in range(6, 12):
        m.on_reading(_r(i * 0.1, 92.0))
    assert len(events) == 1
    assert events[0].active
    assert events[0].elapsed_s == pytest.approx(1.1)
    m.on_reading(_r(1.2, 95.0))
    m.on_reading(_r(1.3, 84.5))  # 히스테리시스(1 dB) 안 → 유지
    assert len(events) == 1
    m.on_reading(_r(1.4, 83.0))
    assert len(events) == 2
    end = events[1]
    assert not end.active
    assert end.level_db == 95.0
    assert end.duration_s == pytest.approx(0.3)


def test_alert_disabled_and_config_change() -> None:
    events: list[AlertEvent] = []
    m = LevelAlertMonitor(AlertConfig(False, 85.0, 0.0), events.append)
    m.on_reading(_r(0.1, 100.0))
    assert events == []
    m.update_config(AlertConfig(True, 85.0, 0.0))
    m.on_reading(_r(0.2, 100.0))
    assert m.active
    m.update_config(AlertConfig(False, 85.0, 0.0), _r(0.3, 100.0))
    assert not m.active
    assert [e.active for e in events] == [True, False]
    m.reset()
    assert not m.active
