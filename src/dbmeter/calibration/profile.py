"""보정 프로필과 JSON 저장소.

offset_db는 미터에 그대로 쓰는 절대값이다: 디지털 RMS 1.0이 몇 dB SPL인지.
(보정량 = 기준값 − 측정값을 기존 오프셋에 더해 새 offset_db를 만든다. calibrator.py 참고)
"""

from __future__ import annotations

import hashlib
import logging
import re
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

logger = logging.getLogger(__name__)

PROFILE_SCHEMA_VERSION = 1
OFFSET_MIN_DB = 0.0
OFFSET_MAX_DB = 200.0


class ReferenceKind(StrEnum):
    CALIBRATOR = "calibrator"  # 음향 교정기 (94/114 dB @ 1 kHz)
    REFERENCE_METER = "reference_meter"  # 기준 소음계 값 입력


class CalibrationReference(BaseModel):
    model_config = ConfigDict(frozen=True)

    kind: ReferenceKind
    level_db: float  # 교정기 출력 또는 기준 계측기 값
    description: str = ""  # 교정기·계측기 모델명 등


class CalibrationProfile(BaseModel):
    model_config = ConfigDict(frozen=True)

    schema_version: int = PROFILE_SCHEMA_VERSION
    device_id: str = Field(min_length=1)
    mic_name: str = ""
    sample_rate: int
    offset_db: float = Field(ge=OFFSET_MIN_DB, le=OFFSET_MAX_DB)
    # 옥타브 밴드 중심 주파수(Hz, 문자열 키) → 보정 dB. Phase 3에서 적용
    band_corrections: dict[str, float] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    reference: CalibrationReference


def profile_filename(device_id: str, sample_rate: int) -> str:
    """장치 ID를 파일명으로: 읽을 수 있는 부분 + 충돌 방지 해시."""
    slug = re.sub(r"[^0-9A-Za-z가-힣]+", "_", device_id).strip("_")[:48] or "device"
    digest = hashlib.sha1(device_id.encode("utf-8")).hexdigest()[:8]
    return f"{slug}-{digest}-{sample_rate}.json"


class ProfileStore:
    """장치·샘플레이트당 프로필 하나를 JSON 파일로 보관한다."""

    def __init__(self, directory: Path) -> None:
        self._dir = directory

    @property
    def directory(self) -> Path:
        return self._dir

    def _path(self, device_id: str, sample_rate: int) -> Path:
        return self._dir / profile_filename(device_id, sample_rate)

    def save(self, profile: CalibrationProfile) -> Path:
        self._dir.mkdir(parents=True, exist_ok=True)
        path = self._path(profile.device_id, profile.sample_rate)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(profile.model_dump_json(indent=2), encoding="utf-8")
        tmp.replace(path)  # 원자적 교체: 저장 중 종료돼도 기존 파일 보존
        return path

    def load(self, device_id: str, sample_rate: int) -> CalibrationProfile | None:
        path = self._path(device_id, sample_rate)
        if not path.exists():
            return None
        try:
            return read_profile(path)
        except (ValidationError, ValueError, OSError):
            logger.warning("보정 프로필을 읽을 수 없어 무시함: %s", path, exc_info=True)
            return None

    def delete(self, device_id: str, sample_rate: int) -> bool:
        path = self._path(device_id, sample_rate)
        if path.exists():
            path.unlink()
            return True
        return False

    def list(self) -> list[CalibrationProfile]:
        if not self._dir.exists():
            return []
        profiles: list[CalibrationProfile] = []
        for path in sorted(self._dir.glob("*.json")):
            try:
                profiles.append(read_profile(path))
            except (ValidationError, ValueError, OSError):
                logger.warning("보정 프로필을 읽을 수 없어 건너뜀: %s", path)
        return profiles


def read_profile(path: Path) -> CalibrationProfile:
    """프로필 파일 하나를 읽는다 (가져오기에도 사용)."""
    return CalibrationProfile.model_validate_json(path.read_text(encoding="utf-8"))


def write_profile(profile: CalibrationProfile, path: Path) -> None:
    """프로필을 임의 경로로 내보낸다."""
    path.write_text(profile.model_dump_json(indent=2), encoding="utf-8")
