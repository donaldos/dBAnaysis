"""측정·표시 설정.

우선순위: 명시 인자(CLI 옵션) > 환경 변수(DBMETER_*) > 설정 파일(settings.json) > 기본값.
설정 파일에는 사용자가 화면에서 바꾸는 항목(PERSISTED_FIELDS)만 저장한다.
"""

from __future__ import annotations

import json
import logging
from contextvars import ContextVar
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, ValidationError, field_validator, model_validator
from pydantic_settings import (
    BaseSettings,
    JsonConfigSettingsSource,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

from dbmeter.core.types import SUPPORTED_SAMPLE_RATES_HZ, DoseStandard, Response, Weighting

logger = logging.getLogger(__name__)

# 보정 전 기본 오프셋: 디지털 RMS 1.0 = 120 dB SPL.
# 일반적인 MEMS 마이크 감도(-26 dBFS @ 94 dB SPL)에 해당한다. [가정]
DEFAULT_OFFSET_DB = 120.0


class ThemeName(StrEnum):
    DARK = "dark"
    LIGHT = "light"


class Language(StrEnum):
    KO = "ko"
    EN = "en"


PERSISTED_FIELDS: frozenset[str] = frozenset(
    {
        "weighting",
        "response",
        "sample_rate",
        "device",
        "wasapi_exclusive",
        "record_sessions",
        "theme",
        "language",
        "ui_refresh_hz",
        "display_floor_db",
        "zone_warn_db",
        "zone_danger_db",
        "last_device_id",
        "octave_fraction",
        "dose_standard",
        "alert_enabled",
        "alert_threshold_db",
        "alert_hold_s",
        "alert_sound",
    }
)

# load_settings()가 읽을 설정 파일 경로 (호출 범위 동안만 설정)
_settings_file: ContextVar[Path | None] = ContextVar("dbmeter_settings_file", default=None)


class MeterSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DBMETER_", frozen=True, extra="ignore")

    # 측정
    weighting: Weighting = Weighting.A
    response: Response = Response.FAST
    sample_rate: int = 48_000
    block_size: int = Field(default=1024, ge=64, le=16_384)
    reading_interval_s: float = Field(default=0.1, gt=0.0, le=1.0)
    # 보정 프로필이 없을 때 쓰는 오프셋. 프로필이 있으면 프로필 값이 우선한다
    offset_db: float = Field(default=DEFAULT_OFFSET_DB, ge=0.0, le=200.0)

    # 입력
    source: Literal["device", "file", "synthetic"] = "device"
    device: int | str | None = None  # None이면 OS 기본 입력 장치
    input_file: Path | None = None
    wasapi_exclusive: bool = False  # Windows WASAPI 단독 모드 (OS 오디오 처리 우회)
    last_device_id: str | None = None  # 장치 변경 감지용

    # 저장
    record_sessions: bool = True

    # 분석 (Phase 3)
    # 실행 중 값: 주파수 분석·도시미터를 파이프라인에 붙일지 (GUI 측정에서 켬, 저장 안 함)
    analysis_enabled: bool = False
    # 실행 중 값: 보정 프로필의 옥타브 밴드 보정 (공칭 주파수 문자열 → dB, 스펙트럼에만 적용)
    band_corrections: dict[str, float] = Field(default_factory=dict)
    octave_fraction: int = 3  # 1: 1/1 옥타브, 3: 1/3 옥타브 표시
    dose_standard: DoseStandard = DoseStandard.NIOSH
    alert_enabled: bool = False
    alert_threshold_db: float = Field(default=85.0, ge=0.0, le=200.0)
    alert_hold_s: float = Field(default=1.0, ge=0.0, le=60.0)
    alert_sound: bool = True

    # 표시
    theme: ThemeName = ThemeName.DARK
    language: Language = Language.KO
    ui_refresh_hz: float = Field(default=10.0, ge=1.0, le=60.0)  # [가정]
    display_floor_db: float = Field(default=20.0, ge=-20.0, le=100.0)
    zone_warn_db: float = Field(default=70.0, ge=0.0, le=200.0)
    zone_danger_db: float = Field(default=85.0, ge=0.0, le=200.0)
    history_s: float = Field(default=300.0, gt=0.0)

    @field_validator("sample_rate")
    @classmethod
    def _check_sample_rate(cls, v: int) -> int:
        if v not in SUPPORTED_SAMPLE_RATES_HZ:
            raise ValueError(f"지원 샘플레이트: {SUPPORTED_SAMPLE_RATES_HZ}")
        return v

    @field_validator("octave_fraction")
    @classmethod
    def _check_octave_fraction(cls, v: int) -> int:
        if v not in (1, 3):
            raise ValueError("octave_fraction은 1 또는 3")
        return v

    @model_validator(mode="after")
    def _check_zones(self) -> MeterSettings:
        if self.zone_warn_db > self.zone_danger_db:
            raise ValueError("zone_warn_db는 zone_danger_db 이하여야 한다")
        return self

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        sources: list[PydanticBaseSettingsSource] = [init_settings, env_settings]
        path = _settings_file.get()
        if path is not None and path.is_file():
            sources.append(
                JsonConfigSettingsSource(settings_cls, json_file=path, json_file_encoding="utf-8")
            )
        return tuple(sources)


def load_settings(path: Path | None, **overrides: Any) -> MeterSettings:
    """설정 파일 + 환경 변수 + overrides로 설정을 만든다.

    설정 파일이 깨졌거나 값이 잘못되면 경고를 남기고 파일 없이 다시 만든다.
    """
    token = _settings_file.set(path)
    try:
        return MeterSettings(**overrides)
    except (ValidationError, ValueError) as exc:
        if path is None or not path.is_file():
            raise
        logger.warning("설정 파일을 무시함 (%s): %s", path, exc)
    finally:
        _settings_file.reset(token)
    return MeterSettings(**overrides)


def save_settings(settings: MeterSettings, path: Path) -> None:
    """사용자 설정 항목만 JSON으로 저장한다 (원자적 교체)."""
    data = settings.model_dump(mode="json", include=set(PERSISTED_FIELDS))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", "utf-8")
    tmp.replace(path)
