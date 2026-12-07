"""측정 세션: 파이프라인을 처리 스레드에서 실행하고 제어한다. CLI와 GUI가 공유한다."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Sequence

from dbmeter.app.config import MeterSettings
from dbmeter.app.pipeline import MeasurementPipeline, create_pipeline
from dbmeter.core.protocols import ClosableSink, Sink
from dbmeter.core.types import LevelReading, Response, Weighting

logger = logging.getLogger(__name__)

PipelineFactory = Callable[[MeterSettings], MeasurementPipeline]
ErrorHandler = Callable[[BaseException], None]


class LatestReadingSink:
    """가장 최근 판독값만 보관한다. 참조 대입은 원자적이므로 락이 필요 없다."""

    def __init__(self) -> None:
        self.latest: LevelReading | None = None

    def on_reading(self, reading: LevelReading) -> None:
        self.latest = reading


class MeasurementSession:
    """파이프라인 하나의 수명(시작·정지·리셋·재설정)을 관리한다."""

    def __init__(self, factory: PipelineFactory = create_pipeline) -> None:
        self._factory = factory
        self._pipeline: MeasurementPipeline | None = None
        self._thread: threading.Thread | None = None
        self.error: BaseException | None = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(
        self,
        settings: MeterSettings,
        sinks: Sequence[Sink],
        on_error: ErrorHandler | None = None,
        on_finished: Callable[[], None] | None = None,
    ) -> None:
        """파이프라인을 만들고 처리 스레드를 시작한다. 장치 오류는 on_error로 전달된다."""
        if self.running:
            raise RuntimeError("이미 측정 중이다")
        self.error = None
        pipeline = self._factory(settings)
        for sink in sinks:
            pipeline.add_sink(sink)
        self._pipeline = pipeline

        def target() -> None:
            try:
                pipeline.run()
            except Exception as exc:
                logger.exception("측정 파이프라인 오류")
                self.error = exc
                if on_error is not None:
                    on_error(exc)
            finally:
                # 기록 Sink 등은 처리 스레드에서 마감한다 (마지막 판독값 이후 호출 보장)
                for sink in sinks:
                    if isinstance(sink, ClosableSink):
                        try:
                            sink.close()
                        except Exception:
                            logger.exception("Sink 마감 실패")
                if on_finished is not None:
                    on_finished()

        self._thread = threading.Thread(target=target, name="dbmeter-pipeline", daemon=True)
        self._thread.start()

    def request_stop(self) -> None:
        """기다리지 않고 정지를 요청한다. 처리 스레드 안(Sink 콜백)에서도 호출할 수 있다."""
        if self._pipeline is not None:
            self._pipeline.stop()

    def stop(self, timeout_s: float = 2.0) -> None:
        if self._pipeline is not None:
            self._pipeline.stop()
        if self._thread is not None:
            self._thread.join(timeout=timeout_s)
            if self._thread.is_alive():
                logger.warning("처리 스레드가 %.1f s 안에 종료되지 않음", timeout_s)
        self._thread = None
        self._pipeline = None

    def wait(self, timeout_s: float | None = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout=timeout_s)

    def reset(self) -> None:
        if self._pipeline is not None:
            self._pipeline.request_reset()

    def reconfigure(self, weighting: Weighting, response: Response) -> None:
        if self._pipeline is not None:
            self._pipeline.request_reconfigure(weighting, response)
