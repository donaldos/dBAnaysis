"""SoundDeviceSource 시작 재시도 (PortAudio를 가짜로 대체, 실제 장치 불필요).

재현 상황: WSLg에서 ALSA 'pulse' 장치는 오디오 서버가 유휴 상태일 때 첫 시작이
'Wait timed out'(PaErrorCode -9987)으로 실패하고, 바로 다시 열면 성공한다.
"""

from __future__ import annotations

import itertools
from typing import Any, ClassVar

import numpy as np
import pytest
import sounddevice as sd

from dbmeter.capture import sounddevice_source as mod
from dbmeter.capture.sounddevice_source import SoundDeviceSource
from dbmeter.core.errors import AudioDeviceError


class FakeStream:
    """start() 시 콜백을 한 번 호출해 블록 하나를 공급하는 가짜 입력 스트림."""

    instances: ClassVar[list[FakeStream]] = []
    failures_left: ClassVar[int] = 0

    def __init__(self, *, callback: Any, blocksize: int, **_: Any) -> None:
        self._callback = callback
        self._blocksize = blocksize
        self.closed = False
        self.active = False
        FakeStream.instances.append(self)

    def start(self) -> None:
        if FakeStream.failures_left > 0:
            FakeStream.failures_left -= 1
            raise sd.PortAudioError("Error starting stream: Wait timed out", -9987)
        self.active = True
        indata = np.full((self._blocksize, 1), 0.5, dtype=np.float32)
        self._callback(indata, self._blocksize, None, None)

    def stop(self) -> None:
        self.active = False

    def close(self) -> None:
        self.closed = True


@pytest.fixture(autouse=True)
def fake_portaudio(monkeypatch: pytest.MonkeyPatch) -> None:
    FakeStream.instances = []
    FakeStream.failures_left = 0
    monkeypatch.setattr(sd, "InputStream", FakeStream)
    monkeypatch.setattr(mod, "_START_RETRY_DELAY_S", 0.0)


def _first_block(src: SoundDeviceSource) -> np.ndarray:
    blocks = src.blocks()
    block = next(blocks)
    src.close()
    blocks.close()
    return block.samples


def test_retries_transient_start_failure() -> None:
    FakeStream.failures_left = 2  # 3번째 시도에서 성공
    src = SoundDeviceSource(block_size=256)
    samples = _first_block(src)
    assert len(samples) == 256
    assert samples[0] == pytest.approx(0.5)
    assert len(FakeStream.instances) == 3
    assert all(s.closed for s in FakeStream.instances[:2])  # 실패한 스트림은 닫힘


def test_gives_up_after_max_attempts() -> None:
    FakeStream.failures_left = 99
    src = SoundDeviceSource(block_size=256)
    with pytest.raises(AudioDeviceError, match=r"Wait timed out"):
        next(src.blocks())
    assert len(FakeStream.instances) == mod._START_ATTEMPTS


def test_invalid_device_is_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = itertools.count()

    def bad_device(**_: Any) -> None:
        next(calls)
        raise ValueError("No input device matching 'nope'")

    monkeypatch.setattr(sd, "InputStream", bad_device)
    with pytest.raises(AudioDeviceError, match="nope"):
        next(SoundDeviceSource(device="nope").blocks())
    assert next(calls) == 1
