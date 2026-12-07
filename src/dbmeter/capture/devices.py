"""입력 장치 정보와 OS 오디오 처리 경고. sounddevice(PortAudio)를 import하지 않는다."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from enum import StrEnum

WASAPI = "Windows WASAPI"
CORE_AUDIO = "Core Audio"
# OS 오디오 엔진(자동 게인·잡음 억제 등 시스템 효과)을 거치지 않는 경로.
# macOS Core Audio의 HAL 입력에는 OS 음성 처리(Voice Isolation 등)가 적용되지 않는다
# (음성 처리 I/O 유닛을 쓰는 앱에만 적용). 내장 마이크 하드웨어 자체 처리는 끌 수 없다.
_BYPASS_HOST_APIS = frozenset({"Windows WDM-KS", CORE_AUDIO})


class OsPlatform(StrEnum):
    WINDOWS = "windows"
    MACOS = "macos"
    LINUX = "linux"


def current_platform(platform: str | None = None) -> OsPlatform:
    p = sys.platform if platform is None else platform
    if p == "win32":
        return OsPlatform.WINDOWS
    if p == "darwin":
        return OsPlatform.MACOS
    return OsPlatform.LINUX


def exclusive_mode_available(platform: OsPlatform | None = None) -> bool:
    """단독 모드(OS 오디오 처리 우회) 설정은 Windows WASAPI에만 있다."""
    return (platform or current_platform()) is OsPlatform.WINDOWS


def mic_permission_hint(platform: OsPlatform | None = None) -> str:
    """입력이 완전히 0일 때 확인할 OS 마이크 권한 위치 (CLI용 한국어)."""
    match platform or current_platform():
        case OsPlatform.MACOS:
            return (
                "시스템 설정 > 개인정보 보호 및 보안 > 마이크에서 이 프로그램을 실행한 "
                "앱(터미널, iTerm, VS Code 등)을 허용한 뒤 그 앱을 다시 시작하라"
            )
        case OsPlatform.WINDOWS:
            return "설정 > 개인 정보 및 보안 > 마이크에서 '데스크톱 앱의 마이크 액세스'를 켜라"
        case _:
            return "마이크가 음소거돼 있지 않은지, 입력 장치가 맞는지 확인하라"


@dataclass(frozen=True, slots=True)
class InputDeviceInfo:
    index: int
    name: str
    host_api: str
    max_input_channels: int
    default_sample_rate: float
    is_default: bool

    @property
    def device_id(self) -> str:
        """장치 식별자. 장치 번호는 재부팅·연결 변경으로 바뀌므로 '호스트 API:이름'을 쓴다."""
        return f"{self.host_api}:{self.name}"

    @property
    def selector(self) -> str:
        """설정에 저장할 장치 지정 문자열. sounddevice가 '이름, 호스트 API'로 정확히 찾는다."""
        return f"{self.name}, {self.host_api}"


def os_processing_warning(host_api: str, *, exclusive: bool) -> str | None:
    """OS 오디오 처리(AGC·잡음 억제)를 우회하지 못하는 경로면 경고 문구 (CLAUDE.md 5절)."""
    if host_api in _BYPASS_HOST_APIS or (host_api == WASAPI and exclusive):
        return None
    if host_api == WASAPI:
        hint = "설정에서 'WASAPI 단독 모드'를 켜면 OS 처리를 우회한다"
    elif host_api.startswith("Windows") or host_api == "MME":
        hint = "같은 마이크의 'Windows WASAPI' 장치를 선택하고 단독 모드를 켜라"
    else:
        hint = "OS 사운드 설정에서 자동 게인·잡음 억제를 꺼라"
    return f"OS 오디오 처리(자동 게인·잡음 억제)가 적용될 수 있어 측정값이 왜곡될 수 있다. {hint}"
