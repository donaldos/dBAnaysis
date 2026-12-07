"""도메인 예외."""


class DbMeterError(Exception):
    """dbmeter 공통 예외."""


class AudioDeviceError(DbMeterError):
    """오디오 장치를 열거나 읽을 수 없음. capture 계층에서 장치 라이브러리 예외를 변환한다."""


class AudioFormatError(DbMeterError):
    """지원하지 않는 샘플레이트·형식."""
