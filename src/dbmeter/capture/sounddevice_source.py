"""sounddevice(PortAudio) 마이크 입력 소스.

실시간 경로 규칙(CLAUDE.md 3.1-4):
  오디오 콜백은 미리 할당한 링 버퍼 슬롯에 샘플을 복사하고 슬롯 번호를 큐에 넣기만 한다.
  콜백 안에서 배열 할당·I/O·로깅을 하지 않는다. 블록 시각(t0)은 콜백이 아니라 읽는 쪽에서
  누적 샘플 수로 계산한다.
"""

from __future__ import annotations

import contextlib
import logging
import queue
import time
from collections.abc import Iterator
from typing import Any

import numpy as np
import sounddevice as sd

from dbmeter.capture.devices import WASAPI, InputDeviceInfo
from dbmeter.core.errors import AudioDeviceError
from dbmeter.core.types import AudioBlock

logger = logging.getLogger(__name__)

_QUEUE_POLL_S = 0.2
_START_ATTEMPTS = 3
_START_RETRY_DELAY_S = 0.5


def _to_info(idx: int, dev: Any, host_apis: Any, default_in: int) -> InputDeviceInfo:
    return InputDeviceInfo(
        index=idx,
        name=str(dev["name"]),
        host_api=str(host_apis[int(dev["hostapi"])]["name"]),
        max_input_channels=int(dev["max_input_channels"]),
        default_sample_rate=float(dev["default_samplerate"]),
        is_default=idx == default_in,
    )


def list_input_devices() -> list[InputDeviceInfo]:
    """입력 채널이 있는 오디오 장치 목록."""
    try:
        devices = sd.query_devices()
        host_apis = sd.query_hostapis()
        default_in = sd.default.device[0]
    except sd.PortAudioError as exc:
        raise AudioDeviceError(f"오디오 장치 목록을 읽을 수 없음: {exc}") from exc
    return [
        _to_info(idx, dev, host_apis, default_in)
        for idx, dev in enumerate(devices)
        if int(dev["max_input_channels"]) > 0
    ]


def resolve_input_device(device: int | str | None) -> InputDeviceInfo:
    """설정값(번호·이름 일부·None=기본 장치)을 실제 입력 장치로 해석한다."""
    try:
        dev = sd.query_devices(device, "input")
        host_apis = sd.query_hostapis()
        default_in = sd.default.device[0]
    except (sd.PortAudioError, ValueError) as exc:
        raise AudioDeviceError(f"입력 장치를 찾을 수 없음 (device={device!r}): {exc}") from exc
    return _to_info(int(dev["index"]), dev, host_apis, default_in)


class SoundDeviceSource:
    """마이크 입력 AudioSource (모노, float32)."""

    def __init__(
        self,
        device: int | str | None = None,
        sample_rate: int = 48_000,
        block_size: int = 1024,
        ring_blocks: int = 64,
        *,
        wasapi_exclusive: bool = False,
    ) -> None:
        self._wasapi_exclusive = wasapi_exclusive
        self._device = device
        self._sample_rate = sample_rate
        self._block_size = block_size
        self._ring_blocks = ring_blocks
        # 콜백이 쓰는 버퍼는 모두 미리 할당
        self._ring = np.zeros((ring_blocks, block_size), dtype=np.float32)
        self._frames = np.zeros(ring_blocks, dtype=np.int64)
        self._write_slot = 0
        self._slots: queue.SimpleQueue[int] = queue.SimpleQueue()
        self._status_count = 0  # 콜백이 보고한 overflow 등 상태 플래그 횟수
        self._overrun_count = 0  # 읽기 지연으로 덮어쓴 블록 수
        self._closed = False

    @property
    def sample_rate(self) -> int:
        return self._sample_rate

    @property
    def status_count(self) -> int:
        return self._status_count

    @property
    def overrun_count(self) -> int:
        return self._overrun_count

    def _callback(self, indata: Any, frames: int, time_info: Any, status: Any) -> None:
        # 실시간 경로: 할당·I/O·로깅·락 금지
        if status:
            self._status_count += 1
        slot = self._write_slot
        n = frames if frames < self._block_size else self._block_size
        np.copyto(self._ring[slot, :n], indata[:n, 0])
        self._frames[slot] = n
        self._write_slot = (slot + 1) % self._ring_blocks
        self._slots.put_nowait(slot)

    def _open_stream(self) -> Any:
        """입력 스트림을 열고 시작한다. 일시적인 PortAudio 오류는 재시도한다.

        WSLg처럼 오디오 서버가 유휴 상태에서 깨어나는 데 시간이 걸리면 첫 시작이
        'Wait timed out'(PaErrorCode -9987)으로 실패하고 재시도하면 성공한다.
        장치 이름 오류(ValueError)는 재시도해도 소용없으므로 바로 실패한다.
        """
        extra: dict[str, Any] = {}
        if self._wasapi_exclusive and resolve_input_device(self._device).host_api == WASAPI:
            # 단독 모드: Windows 오디오 엔진(시스템 효과·자동 게인)을 거치지 않는다
            extra["extra_settings"] = sd.WasapiSettings(exclusive=True)
        last_exc: Exception | None = None
        for attempt in range(1, _START_ATTEMPTS + 1):
            stream = None
            try:
                stream = sd.InputStream(
                    device=self._device,
                    channels=1,
                    samplerate=self._sample_rate,
                    blocksize=self._block_size,
                    dtype="float32",
                    callback=self._callback,
                    **extra,
                )
                stream.start()
                return stream
            except ValueError as exc:
                last_exc = exc
                break
            except sd.PortAudioError as exc:
                last_exc = exc
                if stream is not None:
                    with contextlib.suppress(sd.PortAudioError):
                        stream.close()
                if attempt < _START_ATTEMPTS:
                    logger.warning(
                        "입력 스트림 시작 실패 (%d/%d), %.1f s 후 재시도: %s",
                        attempt,
                        _START_ATTEMPTS,
                        _START_RETRY_DELAY_S,
                        exc,
                    )
                    time.sleep(_START_RETRY_DELAY_S)
        raise AudioDeviceError(
            f"입력 장치를 열 수 없음 (device={self._device!r}, {self._sample_rate} Hz): {last_exc}"
        ) from last_exc

    def blocks(self) -> Iterator[AudioBlock]:
        stream = self._open_stream()
        start_t = time.monotonic()
        emitted = 0
        try:
            while not self._closed:
                try:
                    slot = self._slots.get(timeout=_QUEUE_POLL_S)
                except queue.Empty:
                    if not stream.active:
                        raise AudioDeviceError("입력 스트림이 중단되었다") from None
                    continue
                backlog = self._slots.qsize()
                if backlog >= self._ring_blocks - 1:
                    # 링 버퍼가 한 바퀴 돌아 데이터가 덮어써졌을 수 있다: 밀린 블록을 버린다
                    self._overrun_count += backlog
                    logger.warning("처리 지연으로 오디오 블록 %d개를 버림", backlog)
                    while True:
                        try:
                            slot = self._slots.get_nowait()
                        except queue.Empty:
                            break
                n = int(self._frames[slot])
                samples = self._ring[slot, :n].copy()
                yield AudioBlock(
                    samples=samples,
                    sample_rate=self._sample_rate,
                    t0=start_t + emitted / self._sample_rate,
                )
                emitted += n
        finally:
            try:
                stream.stop()
                stream.close()
            except sd.PortAudioError:
                logger.exception("입력 스트림 종료 중 오류")

    def close(self) -> None:
        self._closed = True
