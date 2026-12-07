"""GUI 문자열 번역 (한/영). 언어 변경은 재시작 후 적용된다."""

from __future__ import annotations

from dbmeter.app.config import Language

_language = Language.KO

# key: (한국어, English)
_STRINGS: dict[str, tuple[str, str]] = {
    # 탭
    "tab.meter": ("측정", "Meter"),
    "tab.history": ("기록", "History"),
    "tab.calibration": ("보정", "Calibration"),
    "tab.settings": ("설정", "Settings"),
    # 측정
    "meter.start": ("시작", "Start"),
    "meter.stop": ("정지", "Stop"),
    "meter.reset": ("리셋", "Reset"),
    "meter.chart": ("차트", "Chart"),
    "meter.elapsed": ("경과 시간", "Elapsed"),
    "meter.running": ("측정 중", "Measuring"),
    "meter.stopped": ("정지", "Stopped"),
    "meter.error": ("오류: {msg}", "Error: {msg}"),
    "meter.uncalibrated": (
        "보정되지 않은 장치입니다. 표시값이 실제와 다를 수 있습니다.",
        "This device is not calibrated. Readings may be inaccurate.",
    ),
    "meter.calibrated": ("보정됨 {date}", "Calibrated {date}"),
    "meter.silent": (
        "마이크 입력이 완전히 무음(0)입니다. 마이크 권한이 막혔을 수 있습니다. {hint}",
        "Microphone input is digital silence (all zeros). Access may be blocked. {hint}",
    ),
    "perm.macos": (
        "시스템 설정 > 개인정보 보호 및 보안 > 마이크에서 실행한 앱(터미널·VS Code 등)을 허용한 뒤 그 앱을 다시 시작하세요.",
        "Allow the launching app (Terminal, VS Code, ...) in System Settings > Privacy & Security > Microphone, then restart it.",
    ),
    "perm.windows": (
        "설정 > 개인 정보 및 보안 > 마이크에서 '데스크톱 앱의 마이크 액세스'를 켜세요.",
        "Turn on 'Let desktop apps access your microphone' in Settings > Privacy & security > Microphone.",
    ),
    "perm.linux": (
        "마이크 음소거와 입력 장치 선택을 확인하세요.",
        "Check that the microphone is not muted and the right input device is selected.",
    ),
    "meter.go_calibrate": ("보정하기", "Calibrate"),
    "chart.time": ("시간 (s)", "Time (s)"),
    # 새 장치
    "device.new.title": ("새 입력 장치", "New input device"),
    "device.new.uncalibrated": (
        "'{name}' 장치를 처음 사용합니다.\n이 장치는 보정되지 않았습니다. 지금 보정하시겠습니까?",
        "Using '{name}' for the first time.\nThis device is not calibrated. Calibrate now?",
    ),
    "device.new.calibrated": (
        "'{name}' 장치로 바뀌었습니다.\n저장된 보정값(offset {offset:.1f} dB, {date})을 적용합니다.",
        "Switched to '{name}'.\nApplying saved calibration (offset {offset:.1f} dB, {date}).",
    ),
    # 보정
    "cal.device": ("장치", "Device"),
    "cal.status": ("보정 상태", "Status"),
    "cal.none": (
        "보정되지 않음 (기본 offset {offset:.1f} dB)",
        "Not calibrated (default offset {offset:.1f} dB)",
    ),
    "cal.profile": (
        "offset {offset:.2f} dB · {kind} {level:.1f} dB · {date}",
        "offset {offset:.2f} dB · {kind} {level:.1f} dB · {date}",
    ),
    "cal.kind.calibrator": ("교정기", "calibrator"),
    "cal.kind.reference_meter": ("기준 계측기", "reference meter"),
    "cal.not_device": (
        "마이크 입력에서만 보정할 수 있습니다.",
        "Only microphone input can be calibrated.",
    ),
    "cal.auto.title": ("자동 보정 (음향 교정기)", "Automatic (acoustic calibrator)"),
    "cal.auto.help": (
        "교정기를 마이크에 장착하고 1 kHz 신호를 켠 뒤 시작을 누르세요. 측정 중에는 일반 측정이 멈춥니다.",
        "Attach the calibrator, switch on the 1 kHz tone and press Start. Measuring pauses meanwhile.",
    ),
    "cal.auto.level": ("교정기 레벨", "Calibrator level"),
    "cal.auto.duration": ("측정 시간", "Duration"),
    "cal.auto.start": ("자동 보정 시작", "Start calibration"),
    "cal.auto.cancel": ("취소", "Cancel"),
    "cal.auto.save": ("결과 저장", "Save result"),
    "cal.auto.result": (
        "측정 {measured:.2f} dB · 표준편차 {stddev:.2f} dB · 보정량 {correction:+.2f} dB → 새 offset {offset:.2f} dB",
        "Measured {measured:.2f} dB · SD {stddev:.2f} dB · correction {correction:+.2f} dB → offset {offset:.2f} dB",
    ),
    "cal.auto.failed": ("보정 실패: {msg}", "Calibration failed: {msg}"),
    "cal.description": ("장비 설명 (선택)", "Equipment (optional)"),
    "cal.manual.title": ("수동 보정 (기준 계측기)", "Manual (reference meter)"),
    "cal.manual.help": (
        "같은 소리를 기준 계측기와 동시에 측정한 뒤 두 Leq를 입력하세요. 가중치(A/C/Z)를 같게 맞추세요.",
        "Measure the same sound with a reference meter, then enter both Leq values. Use the same weighting.",
    ),
    "cal.manual.measured": ("이 프로그램 측정값", "This meter"),
    "cal.manual.use_current": ("현재 Leq 가져오기", "Use current Leq"),
    "cal.manual.reference": ("기준 계측기 값", "Reference meter"),
    "cal.manual.apply": ("보정 적용", "Apply"),
    "cal.profile.title": ("보정 프로필", "Calibration profile"),
    "cal.profile.export": ("내보내기…", "Export…"),
    "cal.profile.import": ("불러오기…", "Import…"),
    "cal.profile.reset": ("보정 초기화", "Reset calibration"),
    "cal.profile.reset_confirm": (
        "이 장치의 보정값을 삭제할까요?",
        "Delete calibration for this device?",
    ),
    "cal.saved": (
        "보정값을 저장했습니다 (offset {offset:.2f} dB).",
        "Calibration saved (offset {offset:.2f} dB).",
    ),
    "cal.exported": ("내보냄: {path}", "Exported: {path}"),
    "cal.imported": ("불러옴: offset {offset:.2f} dB", "Imported: offset {offset:.2f} dB"),
    "cal.reset_done": ("보정값을 삭제했습니다.", "Calibration removed."),
    # 기록
    "hist.refresh": ("새로고침", "Refresh"),
    "hist.export": ("CSV 내보내기…", "Export CSV…"),
    "hist.delete": ("삭제", "Delete"),
    "hist.delete_confirm": ("세션 #{id}을(를) 삭제할까요?", "Delete session #{id}?"),
    "hist.col.start": ("시작", "Start"),
    "hist.col.duration": ("길이", "Duration"),
    "hist.col.weighting": ("가중", "Weighting"),
    "hist.col.device": ("장치", "Device"),
    "hist.col.calibrated": ("보정", "Cal."),
    "hist.recording": ("기록 중", "Recording"),
    "hist.empty": ("저장된 세션이 없습니다.", "No saved sessions."),
    "hist.detail": (
        "{start} ~ {end} · {device} · offset {offset:.1f} dB{cal}",
        "{start} ~ {end} · {device} · offset {offset:.1f} dB{cal}",
    ),
    "hist.exported": ("내보냄: {path}", "Exported: {path}"),
    # 설정
    "set.device": ("입력 장치", "Input device"),
    "set.device.default": ("(OS 기본 장치)", "(System default)"),
    "set.sample_rate": ("샘플레이트", "Sample rate"),
    "set.exclusive": (
        "WASAPI 단독 모드 (OS 오디오 처리 우회)",
        "WASAPI exclusive mode (bypass OS processing)",
    ),
    "set.record": ("측정 세션 자동 저장", "Save measurement sessions"),
    "set.theme": ("테마", "Theme"),
    "set.theme.dark": ("다크", "Dark"),
    "set.theme.light": ("라이트", "Light"),
    "set.language": ("언어", "Language"),
    "set.floor": ("표시 하한 (dB)", "Display floor (dB)"),
    "set.refresh": ("화면 갱신 (Hz)", "Refresh rate (Hz)"),
    "set.zone_warn": ("주의 구간 시작 (dB)", "Warning from (dB)"),
    "set.zone_danger": ("위험 구간 시작 (dB)", "Danger from (dB)"),
    "set.save": ("저장", "Save"),
    "set.revert": ("되돌리기", "Revert"),
    "set.saved": ("설정을 저장했습니다.", "Settings saved."),
    "set.restart_language": (
        "언어 변경은 다시 시작하면 적용됩니다.",
        "Restart to apply the language change.",
    ),
    "set.invalid": ("설정값이 올바르지 않습니다: {msg}", "Invalid settings: {msg}"),
    "set.data_dir": ("데이터 폴더: {path}", "Data folder: {path}"),
    # 공통
    "common.yes": ("예", "Yes"),
    "common.no": ("아니오", "No"),
    "common.seconds": ("{n} 초", "{n} s"),
}


def set_language(language: Language) -> None:
    global _language
    _language = language


def current_language() -> Language:
    return _language


def tr(key: str, **kwargs: object) -> str:
    """번역 문자열. 없는 키는 키 자체를 반환한다(누락을 화면에서 바로 알 수 있게)."""
    pair = _STRINGS.get(key)
    if pair is None:
        return key
    text = pair[0] if _language is Language.KO else pair[1]
    return text.format(**kwargs) if kwargs else text


def keys() -> frozenset[str]:
    return frozenset(_STRINGS)
