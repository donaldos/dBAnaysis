"""애플리케이션 서비스: 설정·보정 프로필·세션 저장소를 측정 준비에 연결한다.

구체 저장소 생성은 app.pipeline.create_services()(Composition Root)에서 한다.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from dbmeter.app.config import MeterSettings, load_settings, save_settings
from dbmeter.app.input_check import DigitalSilenceWatch
from dbmeter.app.paths import AppPaths
from dbmeter.calibration.profile import CalibrationProfile, CalibrationReference, ProfileStore
from dbmeter.capture.devices import InputDeviceInfo, os_processing_warning
from dbmeter.core.protocols import Sink
from dbmeter.storage.models import SessionMeta
from dbmeter.storage.recorder import SessionRecorder
from dbmeter.storage.repository import SessionRepository

logger = logging.getLogger(__name__)

DeviceResolver = Callable[[int | str | None], InputDeviceInfo]

__all__ = ["AppServices", "InputDeviceInfo", "MeasurementSetup"]


@dataclass(frozen=True, slots=True)
class MeasurementSetup:
    """측정 시작 직전에 확정된 구성. settings.offset_db에는 보정 프로필이 반영돼 있다."""

    settings: MeterSettings
    device_id: str
    device_name: str
    host_api: str
    profile: CalibrationProfile | None
    os_warning: str | None = None

    @property
    def calibrated(self) -> bool:
        return self.profile is not None

    @property
    def is_device(self) -> bool:
        return self.settings.source == "device"


@dataclass
class AppServices:
    paths: AppPaths
    profiles: ProfileStore
    repository: SessionRepository
    device_resolver: DeviceResolver
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))

    # ------------------------------------------------------------ 설정
    def load_settings(self, **overrides: Any) -> MeterSettings:
        return load_settings(self.paths.settings_file, **overrides)

    def save_settings(self, settings: MeterSettings) -> None:
        save_settings(settings, self.paths.settings_file)

    # ------------------------------------------------------------ 측정 준비
    def prepare(self, settings: MeterSettings) -> MeasurementSetup:
        """장치를 확인하고 보정 프로필을 적용한다. 장치 오류는 AudioDeviceError."""
        if settings.source == "device":
            info = self.device_resolver(settings.device)
            profile = self.profiles.load(info.device_id, settings.sample_rate)
            effective = (
                settings.model_copy(
                    update={
                        "offset_db": profile.offset_db,
                        "band_corrections": dict(profile.band_corrections),
                    }
                )
                if profile is not None
                else settings.model_copy(update={"band_corrections": {}})
            )
            return MeasurementSetup(
                settings=effective,
                device_id=info.device_id,
                device_name=info.name,
                host_api=info.host_api,
                profile=profile,
                os_warning=os_processing_warning(
                    info.host_api, exclusive=settings.wasapi_exclusive
                ),
            )
        if settings.source == "file":
            name = settings.input_file.name if settings.input_file else "?"
            return MeasurementSetup(settings, f"file:{name}", name, "file", None)
        return MeasurementSetup(settings, "synthetic", "합성 신호", "synthetic", None)

    def is_new_device(self, setup: MeasurementSetup) -> bool:
        """마지막으로 쓴 장치와 다르면 True (CLAUDE.md 5절: 장치가 바뀌면 보정 여부를 묻는다)."""
        return setup.is_device and setup.settings.last_device_id != setup.device_id

    def remember_device(self, settings: MeterSettings, setup: MeasurementSetup) -> MeterSettings:
        """현재 장치를 마지막 장치로 저장한다."""
        updated = settings.model_copy(update={"last_device_id": setup.device_id})
        self.save_settings(updated)
        return updated

    def recording_sinks(
        self, setup: MeasurementSetup, on_session_finished: Callable[[int], None] | None = None
    ) -> list[Sink]:
        if not setup.settings.record_sessions:
            return []
        s = setup.settings
        meta = SessionMeta(
            started_at=self.clock(),
            device_id=setup.device_id,
            device_name=setup.device_name,
            sample_rate=s.sample_rate,
            weighting=s.weighting,
            response=s.response,
            offset_db=s.offset_db,
            calibrated=setup.calibrated,
            calibrated_at=setup.profile.created_at if setup.profile else None,
            source=s.source,
        )
        return [
            SessionRecorder(
                self.repository, meta, clock=self.clock, on_session_finished=on_session_finished
            )
        ]

    def input_check_sinks(
        self, setup: MeasurementSetup, on_silent_changed: Callable[[bool], None]
    ) -> list[Sink]:
        """마이크 입력이 완전히 0이면(권한 차단 등) 알리는 Sink. 마이크 입력에만 붙인다."""
        if not setup.is_device:
            return []
        return [DigitalSilenceWatch(setup.settings.offset_db, on_silent_changed)]

    # ------------------------------------------------------------ 보정
    def save_calibration(
        self,
        setup: MeasurementSetup,
        offset_db: float,
        reference: CalibrationReference,
        mic_name: str = "",
    ) -> CalibrationProfile:
        if not setup.is_device:
            raise ValueError("마이크 입력 장치만 보정할 수 있다")
        profile = CalibrationProfile(
            device_id=setup.device_id,
            mic_name=mic_name or setup.device_name,
            sample_rate=setup.settings.sample_rate,
            offset_db=offset_db,
            created_at=self.clock(),
            reference=reference,
        )
        self.profiles.save(profile)
        return profile

    def import_calibration(
        self, setup: MeasurementSetup, profile: CalibrationProfile
    ) -> CalibrationProfile:
        """가져온 프로필을 현재 장치에 적용한다 (다른 PC에서 만든 보정값 재사용)."""
        adopted = profile.model_copy(
            update={"device_id": setup.device_id, "sample_rate": setup.settings.sample_rate}
        )
        self.profiles.save(adopted)
        return adopted

    def reset_calibration(self, setup: MeasurementSetup) -> bool:
        return self.profiles.delete(setup.device_id, setup.settings.sample_rate)
