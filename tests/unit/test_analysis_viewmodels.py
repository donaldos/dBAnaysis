"""3단계 ViewModel: 스펙트럼·스펙트로그램·도시미터·알림 (pytest-qt, 가짜 설정 저장소)."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pytest
from pytestqt.qtbot import QtBot

from dbmeter.app.config import MeterSettings
from dbmeter.capture.synthetic_source import sine
from dbmeter.core.types import (
    AudioBlock,
    DoseReading,
    DoseStandard,
    LevelReading,
    Response,
    SpectrumFrame,
    Weighting,
)
from dbmeter.dsp.dosimeter import CRITERIA, NoiseDosimeter, summarize
from dbmeter.dsp.spectrum import SpectrumAnalyzer
from dbmeter.ui.qt.viewmodels.alert_viewmodel import AlertViewModel
from dbmeter.ui.qt.viewmodels.dosimeter_viewmodel import (
    DosimeterViewModel,
    format_duration,
    format_pct,
)
from dbmeter.ui.qt.viewmodels.meter_viewmodel import Zone
from dbmeter.ui.qt.viewmodels.spectrum_viewmodel import (
    SpectrogramViewModel,
    SpectrumMode,
    SpectrumViewModel,
    band_label,
    format_hz,
)

FS = 48_000
OFFSET_DB = 120.0


@dataclass
class FakePrefs:
    settings: MeterSettings = field(default_factory=MeterSettings)
    saved: list[dict[str, Any]] = field(default_factory=list)

    def set_preferences(self, **updates: Any) -> None:
        self.saved.append(updates)
        self.settings = self.settings.model_copy(update=updates)


def _frames(freq_hz: float, level_db: float, seconds: float) -> list[SpectrumFrame]:
    an = SpectrumAnalyzer(FS, offset_db=OFFSET_DB)
    x = sine(freq_hz, level_db - OFFSET_DB, seconds, FS)
    frames: list[SpectrumFrame] = []
    for i in range(0, x.size, 4800):
        frames += an.process(AudioBlock(x[i : i + 4800], FS, i / FS))
    return frames


def _reading(spl: float, elapsed_s: float) -> LevelReading:
    return LevelReading(
        t=elapsed_s,
        spl=spl,
        leq=spl,
        lmax=spl,
        lmin=spl,
        peak=spl + 3,
        weighting=Weighting.A,
        response=Response.FAST,
        elapsed_s=elapsed_s,
    )


# ------------------------------------------------------------------ 스펙트럼
@pytest.fixture(scope="module")
def tone_frames() -> list[SpectrumFrame]:
    return _frames(1000.0, 80.0, 2.0)


def test_spectrum_vm_bands_and_dominant(qtbot: QtBot, tone_frames: list[SpectrumFrame]) -> None:
    prefs = FakePrefs()
    vm = SpectrumViewModel(prefs, prefs.settings, auto_refresh=False)
    assert vm.band_data()[1].size == 0
    assert math.isnan(vm.dominant[0])

    with qtbot.waitSignal(vm.changed):
        vm.on_spectrum(tone_frames[-1])
        vm.flush()
    nominal, values = vm.band_data()
    assert len(nominal) == values.size
    k = nominal.index(1000.0)
    assert values[k] == pytest.approx(80.0, abs=0.3)
    assert values.min() >= prefs.settings.display_floor_db  # 하한으로 자름
    f, db = vm.dominant
    assert f == pytest.approx(1000.0, rel=0.005)
    assert db == pytest.approx(80.0, abs=0.5)
    assert vm.unit_label == "dB(Z)"

    # 1/1 옥타브 전환은 설정에 저장된다
    vm.set_mode(SpectrumMode.OCTAVE, 1)
    assert prefs.saved == [{"octave_fraction": 1}]
    nominal, values = vm.band_data()
    assert values[nominal.index(1000.0)] == pytest.approx(80.0, abs=0.3)

    vm.set_use_leq(True)
    assert vm.band_data()[1].size == len(nominal)

    vm.set_mode(SpectrumMode.FFT)
    freqs, levels = vm.fft_data()
    assert freqs[0] > 0  # DC 제외
    assert freqs[int(np.argmax(levels))] == pytest.approx(1000.0, abs=6.0)

    vm.on_running_changed(True)
    assert vm.frame is None


def test_spectrum_vm_flushes_only_when_dirty(
    qtbot: QtBot, tone_frames: list[SpectrumFrame]
) -> None:
    prefs = FakePrefs()
    vm = SpectrumViewModel(prefs, prefs.settings, auto_refresh=False)
    with qtbot.assertNotEmitted(vm.changed):
        vm.flush()
    vm.on_spectrum(tone_frames[0])
    with qtbot.waitSignal(vm.changed):
        vm.flush()


def test_spectrogram_vm_ring_buffer(qtbot: QtBot, tone_frames: list[SpectrumFrame]) -> None:
    settings = MeterSettings()
    vm = SpectrogramViewModel(settings, auto_refresh=False, window_s=1.0)
    assert vm.image() is None
    rows = round(1.0 / settings.reading_interval_s)
    for fr in tone_frames:
        vm.on_spectrum(fr)
    img = vm.image()
    assert img is not None
    freqs = vm.frequencies_hz
    assert freqs is not None
    assert img.shape == (rows, freqs.size)
    assert vm.frames == rows
    # 마지막 행이 가장 최근 프레임
    np.testing.assert_array_equal(img[-1], tone_frames[-1].log_db)
    # 1 kHz 부근이 가장 밝다
    assert freqs[int(np.argmax(img[-1]))] == pytest.approx(1000.0, rel=0.05)

    vm.clear()
    img = vm.image()
    assert img is not None
    assert vm.frames == 0
    assert np.all(img == settings.display_floor_db)
    lo, hi = vm.levels
    assert hi - lo == pytest.approx(70.0)


def test_format_helpers() -> None:
    assert format_hz(math.nan) == "--"
    assert format_hz(1234.0) == "1.23 kHz"
    assert format_hz(250.0) == "250 Hz"
    assert format_hz(31.5) == "31.5 Hz"
    assert band_label(1000.0) == "1k"
    assert band_label(12500.0) == "12.5k"
    assert band_label(31.5) == "31.5"
    assert format_duration(math.inf) == "> 24 h"
    assert format_duration(3725.0) == "01:02:05"
    assert format_duration(math.nan) == "--:--:--"
    assert format_pct(5.0) == "5.00 %"
    assert format_pct(150.0) == "150.0 %"
    assert format_pct(5000.0) == "> 999 %"


# ------------------------------------------------------------------ 도시미터
def _dose(dose_pct: float, elapsed_s: float = 3600.0) -> DoseReading:
    results = tuple(summarize(c, dose_pct, elapsed_s) for c in CRITERIA.values())
    return DoseReading(t=elapsed_s, elapsed_s=elapsed_s, las_db=80.0, laeq_db=80.0, results=results)


def test_dosimeter_vm_zone_and_standard(qtbot: QtBot) -> None:
    prefs = FakePrefs()
    vm = DosimeterViewModel(prefs)
    assert vm.result is None
    assert vm.zone is Zone.SAFE
    with qtbot.waitSignal(vm.changed):
        vm.on_dose(_dose(10.0))
    assert vm.zone is Zone.SAFE
    vm.on_dose(_dose(60.0))
    assert vm.zone is Zone.WARN
    vm.on_dose(_dose(120.0))
    assert vm.zone is Zone.DANGER
    r = vm.result
    assert r is not None
    assert r.standard is DoseStandard.NIOSH

    vm.set_standard(DoseStandard.OSHA)
    assert prefs.saved == [{"dose_standard": DoseStandard.OSHA}]
    assert vm.criterion is CRITERIA[DoseStandard.OSHA]
    r = vm.result
    assert r is not None
    assert r.standard is DoseStandard.OSHA
    vm.set_standard(DoseStandard.OSHA)  # 같은 값은 저장하지 않는다
    assert len(prefs.saved) == 1

    vm.on_running_changed(True)
    assert vm.latest is None


def test_dosimeter_vm_with_real_dosimeter(qtbot: QtBot) -> None:
    """NIOSH 85 dBA 연속 → 1시간에 12.5 %. 도시미터 출력이 그대로 표시된다."""
    dm = NoiseDosimeter(FS, offset_db=OFFSET_DB)
    x = sine(1000.0, 85.0 - OFFSET_DB, 3.0, FS)
    readings = dm.process(AudioBlock(x, FS, 0.0))
    assert readings
    prefs = FakePrefs()
    vm = DosimeterViewModel(prefs)
    vm.on_dose(readings[-1])
    r = vm.result
    assert r is not None
    # 3초(시간 가중 상승 포함) 노출량: 3/28800 × 100 % 근처
    assert 0 < r.dose_pct < 3.0 / 28_800 * 100 * 1.01


# ------------------------------------------------------------------ 알림
def test_alert_vm_log_and_persistence(qtbot: QtBot) -> None:
    prefs = FakePrefs()
    vm = AlertViewModel(prefs)
    assert not vm.config.enabled
    vm.set_enabled(True)
    vm.set_threshold_db(80.0)
    vm.set_hold_s(0.5)
    assert prefs.settings.alert_enabled
    assert prefs.settings.alert_threshold_db == 80.0
    assert prefs.settings.alert_hold_s == 0.5

    vm.on_reading(_reading(85.0, 0.0))
    assert not vm.active
    with qtbot.waitSignal(vm.alert_started):
        vm.on_reading(_reading(90.0, 0.5))
    assert vm.active
    assert len(vm.log) == 1
    assert math.isnan(vm.log[0].duration_s)  # 진행 중

    vm.on_reading(_reading(79.5, 1.0))  # 히스테리시스(1 dB) 안: 유지
    assert vm.active
    vm.on_reading(_reading(78.0, 2.0))
    assert not vm.active
    entry = vm.log[0]
    assert entry.start_db == 90.0
    assert entry.max_db == 90.0
    assert entry.duration_s == pytest.approx(1.5)

    vm.set_sound(False)
    assert not vm.sound
    assert prefs.settings.alert_sound is False
    vm.clear_log()
    assert vm.log == []


def test_alert_vm_disable_ends_active_alert(qtbot: QtBot) -> None:
    prefs = FakePrefs(MeterSettings(alert_enabled=True, alert_threshold_db=80.0, alert_hold_s=0.0))
    vm = AlertViewModel(prefs)
    vm.on_reading(_reading(90.0, 0.0))
    assert vm.active
    vm.set_enabled(False)
    assert not vm.active
    assert not math.isnan(vm.log[0].duration_s)


def test_alert_vm_restart_closes_active_entry(qtbot: QtBot) -> None:
    prefs = FakePrefs(MeterSettings(alert_enabled=True, alert_threshold_db=80.0, alert_hold_s=0.0))
    vm = AlertViewModel(prefs)
    vm.on_reading(_reading(90.0, 0.0))
    vm.on_reading(_reading(92.0, 0.1))
    vm.on_running_changed(False)
    assert not vm.active
    entry = vm.log[0]
    assert entry.max_db == 92.0
    assert entry.duration_s >= 0.0
