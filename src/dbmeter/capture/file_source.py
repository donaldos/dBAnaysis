"""WAV 등 오디오 파일을 블록 단위로 읽는 AudioSource."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import numpy as np
import soundfile as sf

from dbmeter.core.errors import AudioFormatError
from dbmeter.core.types import SUPPORTED_SAMPLE_RATES_HZ, AudioBlock


class FileSource:
    """오디오 파일을 읽는다. 다채널은 평균해 모노로 만든다."""

    def __init__(self, path: Path | str, block_size: int = 1024, *, t0: float = 0.0) -> None:
        self._path = Path(path)
        self._block_size = block_size
        self._t0 = t0
        self._closed = False
        try:
            info = sf.info(str(self._path))
        except (sf.LibsndfileError, RuntimeError) as exc:
            raise AudioFormatError(f"오디오 파일을 열 수 없음: {self._path}") from exc
        self._sample_rate = int(info.samplerate)
        if self._sample_rate not in SUPPORTED_SAMPLE_RATES_HZ:
            raise AudioFormatError(
                f"지원하지 않는 샘플레이트 {self._sample_rate} Hz "
                f"(지원: {', '.join(map(str, SUPPORTED_SAMPLE_RATES_HZ))})"
            )

    @property
    def sample_rate(self) -> int:
        return self._sample_rate

    def blocks(self) -> Iterator[AudioBlock]:
        emitted = 0
        with sf.SoundFile(str(self._path)) as f:
            for frame in f.blocks(blocksize=self._block_size, dtype="float32", always_2d=True):
                if self._closed:
                    return
                mono = frame.mean(axis=1, dtype=np.float32) if frame.shape[1] > 1 else frame[:, 0]
                samples = np.ascontiguousarray(mono, dtype=np.float32)
                yield AudioBlock(
                    samples=samples,
                    sample_rate=self._sample_rate,
                    t0=self._t0 + emitted / self._sample_rate,
                )
                emitted += len(samples)

    def close(self) -> None:
        self._closed = True
