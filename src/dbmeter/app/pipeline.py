"""Composition Root: 구체 클래스는 여기서만 생성·연결한다.

데이터 흐름: AudioSource → LevelMeter(가중치·시간가중·보정·지표) → EventBus → Sink*
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass

from dbmeter.app.config import MeterSettings
from dbmeter.app.paths import AppPaths, default_paths
from dbmeter.app.services import AppServices
from dbmeter.calibration.profile import ProfileStore
from dbmeter.capture.devices import InputDeviceInfo
from dbmeter.core.events import EventBus
from dbmeter.core.protocols import AudioSource, Sink
from dbmeter.core.types import LevelReading, Response, Weighting
from dbmeter.dsp.metrics import LevelMeter
from dbmeter.storage.sqlite_repo import SqliteSessionRepository

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class _Reconfigure:
    weighting: Weighting
    response: Response


class MeasurementPipeline:
    """소스에서 블록을 읽어 미터로 처리하고 판독값을 버스에 발행한다.

    run()은 처리 스레드에서 블로킹 실행된다. 다른 스레드에서 오는 제어 요청(reset,
    reconfigure, offset)은 다음 블록 경계에서 처리 스레드가 적용한다.
    """

    def __init__(self, source: AudioSource, meter: LevelMeter, bus: EventBus[LevelReading]) -> None:
        self._source = source
        self._meter = meter
        self._bus = bus
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._pending_reset = False
        self._pending_reconfigure: _Reconfigure | None = None
        self._pending_offset_db: float | None = None

    @property
    def bus(self) -> EventBus[LevelReading]:
        return self._bus

    @property
    def meter(self) -> LevelMeter:
        return self._meter

    def add_sink(self, sink: Sink) -> None:
        self._bus.subscribe(sink.on_reading)

    # ---- 제어 (스레드 안전)
    def request_reset(self) -> None:
        with self._lock:
            self._pending_reset = True

    def request_reconfigure(self, weighting: Weighting, response: Response) -> None:
        with self._lock:
            self._pending_reconfigure = _Reconfigure(weighting, response)

    def request_offset_db(self, offset_db: float) -> None:
        with self._lock:
            self._pending_offset_db = offset_db

    def stop(self) -> None:
        self._stop.set()
        self._source.close()

    # ---- 실행
    def run(self) -> None:
        try:
            for block in self._source.blocks():
                if self._stop.is_set():
                    break
                self._apply_pending()
                for reading in self._meter.process(block):
                    self._bus.publish(reading)
        finally:
            self._source.close()

    def _apply_pending(self) -> None:
        with self._lock:
            reset, self._pending_reset = self._pending_reset, False
            reconf, self._pending_reconfigure = self._pending_reconfigure, None
            offset, self._pending_offset_db = self._pending_offset_db, None
        if reconf is not None:
            self._meter = LevelMeter(
                reconf.weighting,
                reconf.response,
                self._meter.sample_rate,
                offset_db=self._meter.offset_db,
                reading_interval_s=self._meter.reading_interval_s,
            )
        elif reset:
            self._meter.reset()
        if offset is not None:
            self._meter.offset_db = offset


def create_source(settings: MeterSettings) -> AudioSource:
    """설정에 맞는 오디오 소스를 생성한다."""
    if settings.source == "file":
        from dbmeter.capture.file_source import FileSource

        if settings.input_file is None:
            raise ValueError("source='file'에는 input_file이 필요하다")
        return FileSource(settings.input_file, settings.block_size)
    if settings.source == "synthetic":
        from dbmeter.capture.synthetic_source import SyntheticSource, pink_noise

        # 시연용: 약 65 dB SPL 분홍 잡음을 실시간 속도로 반복 재생
        signal = pink_noise(65.0 - settings.offset_db, 10.0, settings.sample_rate)
        return SyntheticSource(
            signal, settings.sample_rate, settings.block_size, realtime=True, loop=True
        )
    from dbmeter.capture.sounddevice_source import SoundDeviceSource

    return SoundDeviceSource(
        device=settings.device,
        sample_rate=settings.sample_rate,
        block_size=settings.block_size,
        wasapi_exclusive=settings.wasapi_exclusive,
    )


def create_pipeline(
    settings: MeterSettings, source: AudioSource | None = None
) -> MeasurementPipeline:
    """설정으로 파이프라인을 조립한다. source를 주면 그것을 사용한다(테스트용)."""
    src = source if source is not None else create_source(settings)
    meter = LevelMeter(
        settings.weighting,
        settings.response,
        src.sample_rate,
        offset_db=settings.offset_db,
        reading_interval_s=settings.reading_interval_s,
    )
    return MeasurementPipeline(src, meter, EventBus[LevelReading]())


def create_services(paths: AppPaths | None = None) -> AppServices:
    """사용자 데이터 저장소(설정 파일·보정 프로필·세션 DB)를 조립한다."""
    p = paths if paths is not None else default_paths()
    return AppServices(
        paths=p,
        profiles=ProfileStore(p.profiles_dir),
        repository=SqliteSessionRepository(p.sessions_db),
        device_resolver=_resolve_device,
    )


def _resolve_device(device: int | str | None) -> InputDeviceInfo:
    from dbmeter.capture.sounddevice_source import resolve_input_device

    return resolve_input_device(device)
