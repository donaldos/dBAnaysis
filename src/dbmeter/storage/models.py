"""세션 저장 모델."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from dbmeter.core.types import Response, Weighting


@dataclass(frozen=True, slots=True)
class SessionMeta:
    """측정 세션 메타데이터. 시각은 UTC aware datetime."""

    started_at: datetime
    device_id: str
    device_name: str
    sample_rate: int
    weighting: Weighting
    response: Response
    offset_db: float
    calibrated: bool
    calibrated_at: datetime | None = None
    source: str = "device"
    note: str = ""


@dataclass(frozen=True, slots=True)
class SecondSummary:
    """1초 요약. second는 세션 시작부터 0-based, 구간은 (second, second+1] s."""

    second: int
    leq: float
    lmax: float
    lmin: float  # 워밍업 구간 등 값이 없으면 NaN
    peak: float


@dataclass(frozen=True, slots=True)
class SessionStats:
    duration_s: float
    leq: float
    lmax: float
    lmin: float
    peak: float


@dataclass(frozen=True, slots=True)
class SessionRecord:
    id: int
    meta: SessionMeta
    ended_at: datetime | None  # None이면 기록 중이거나 비정상 종료
    stats: SessionStats | None
