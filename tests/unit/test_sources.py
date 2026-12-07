from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from dbmeter.capture.file_source import FileSource
from dbmeter.capture.synthetic_source import SyntheticSource, pink_noise, sine, white_noise
from dbmeter.core.errors import AudioFormatError


@pytest.mark.parametrize("gen", [white_noise, pink_noise])
def test_noise_rms_level(gen: object) -> None:
    x = gen(-20.0, 1.0, 48_000)  # type: ignore[operator]
    assert 20 * np.log10(np.sqrt(np.mean(x.astype(np.float64) ** 2))) == pytest.approx(
        -20, abs=0.01
    )


def test_sine_rms_level() -> None:
    x = sine(1000.0, -26.0, 1.0, 48_000).astype(np.float64)
    assert 20 * np.log10(np.sqrt(np.mean(x**2))) == pytest.approx(-26.0, abs=0.001)


def test_synthetic_blocks_cover_signal_with_timestamps() -> None:
    x = np.arange(2500, dtype=np.float32)
    blocks = list(SyntheticSource(x, 1000, 1000).blocks())
    assert [len(b.samples) for b in blocks] == [1000, 1000, 500]
    assert [b.t0 for b in blocks] == [0.0, 1.0, 2.0]
    np.testing.assert_array_equal(np.concatenate([b.samples for b in blocks]), x)


def test_file_source_reads_and_mixes_to_mono(tmp_path: Path) -> None:
    path = tmp_path / "stereo.wav"
    left = sine(1000.0, -20.0, 0.5, 48_000)
    sf.write(path, np.stack([left, left], axis=1), 48_000, subtype="FLOAT")
    src = FileSource(path, block_size=4096)
    out = np.concatenate([b.samples for b in src.blocks()])
    np.testing.assert_allclose(out, left, atol=1e-7)


def test_file_source_rejects_unsupported_rate(tmp_path: Path) -> None:
    path = tmp_path / "x.wav"
    sf.write(path, np.zeros(100, dtype=np.float32), 16_000)
    with pytest.raises(AudioFormatError):
        FileSource(path)
