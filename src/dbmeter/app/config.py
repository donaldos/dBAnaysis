"""측정 설정. 환경 변수(DBMETER_*)로 덮어쓸 수 있다."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from dbmeter.core.types import SUPPORTED_SAMPLE_RATES_HZ, Response, Weighting

# 보정 전 기본 오프셋: 디지털 RMS 1.0 = 120 dB SPL.
# 일반적인 MEMS 마이크 감도(-26 dBFS @ 94 dB SPL)에 해당한다. [가정]
DEFAULT_OFFSET_DB = 120.0


class MeterSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DBMETER_", frozen=True)

    # 측정
    weighting: Weighting = Weighting.A
    response: Response = Response.FAST
    sample_rate: int = 48_000
    block_size: int = Field(default=1024, ge=64, le=16_384)
    reading_interval_s: float = Field(default=0.1, gt=0.0, le=1.0)
    offset_db: float = Field(default=DEFAULT_OFFSET_DB, ge=0.0, le=200.0)

    # 입력
    source: Literal["device", "file", "synthetic"] = "device"
    device: int | str | None = None  # None이면 OS 기본 입력 장치
    input_file: Path | None = None

    # 표시
    ui_refresh_hz: float = Field(default=10.0, gt=0.0, le=60.0)  # [가정]
    display_floor_db: float = 20.0
    zone_warn_db: float = 70.0
    zone_danger_db: float = 85.0
    history_s: float = Field(default=300.0, gt=0.0)

    @field_validator("sample_rate")
    @classmethod
    def _check_sample_rate(cls, v: int) -> int:
        if v not in SUPPORTED_SAMPLE_RATES_HZ:
            raise ValueError(f"지원 샘플레이트: {SUPPORTED_SAMPLE_RATES_HZ}")
        return v
