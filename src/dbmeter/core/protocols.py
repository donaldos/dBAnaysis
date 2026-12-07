"""파이프라인 역할 프로토콜: AudioSource → Stage* → Meter·Analyzer → Sink*."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Protocol, runtime_checkable

from dbmeter.core.types import AudioBlock, DoseReading, LevelReading, SpectrumFrame


class AudioSource(Protocol):
    """오디오 블록 공급자. 소스가 끝나거나 close()되면 blocks()가 종료된다."""

    @property
    def sample_rate(self) -> int: ...

    def blocks(self) -> Iterator[AudioBlock]: ...

    def close(self) -> None: ...


class Stage(Protocol):
    """샘플 영역 처리 단계. 블록 경계에서 상태를 보존해야 한다."""

    def process(self, block: AudioBlock) -> AudioBlock: ...

    def reset(self) -> None: ...


class Sink(Protocol):
    """LevelReading 소비자."""

    def on_reading(self, reading: LevelReading) -> None: ...


@runtime_checkable
class SpectrumSink(Protocol):
    """SpectrumFrame 소비자 (주파수 분석을 켠 파이프라인에서만 호출)."""

    def on_spectrum(self, frame: SpectrumFrame) -> None: ...


@runtime_checkable
class DoseSink(Protocol):
    """DoseReading 소비자 (주파수 분석을 켠 파이프라인에서만 호출)."""

    def on_dose(self, reading: DoseReading) -> None: ...


@runtime_checkable
class ClosableSink(Protocol):
    """측정이 끝나면 close()를 호출받는 Sink (기록 마감 등)."""

    def on_reading(self, reading: LevelReading) -> None: ...

    def close(self) -> None: ...
