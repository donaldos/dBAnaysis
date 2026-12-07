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
    "tab.spectrum": ("스펙트럼", "Spectrum"),
    "tab.spectrogram": ("스펙트로그램", "Spectrogram"),
    "tab.dosimeter": ("도시미터", "Dosimeter"),
    "tab.alerts": ("알림", "Alerts"),
    # 스펙트럼
    "spec.fft": ("FFT", "FFT"),
    "spec.third": ("1/3 옥타브", "1/3 octave"),
    "spec.octave": ("1/1 옥타브", "1/1 octave"),
    "spec.leq": ("Leq (누적)", "Leq (cumulative)"),
    "spec.dominant": ("지배 주파수 {freq} · {level} dB", "Dominant {freq} · {level} dB"),
    "spec.dominant_none": ("지배 주파수 --", "Dominant --"),
    "spec.freq": ("주파수 (Hz)", "Frequency (Hz)"),
    "spec.band": ("밴드 중심 주파수 (Hz)", "Band centre (Hz)"),
    "spec.waiting": ("측정을 시작하면 표시됩니다.", "Start measuring to see the spectrum."),
    "spec.fft_note": (
        "Hann 창 8192점 · 빈별 레벨 · 측정 응답 속도로 평균",
        "Hann 8192 points · level per bin · averaged with the meter response",
    ),
    "sgram.note": (
        "최근 {s:.0f}초 · 로그 주파수 · 색 범위 {lo:.0f}~{hi:.0f} {unit}",
        "Last {s:.0f} s · log frequency · colour range {lo:.0f}–{hi:.0f} {unit}",
    ),
    # 도시미터
    "dose.standard": ("노출 기준", "Criterion"),
    "dose.dose": ("노출량", "Dose"),
    "dose.twa": ("TWA (8 h)", "TWA (8 h)"),
    "dose.projected": ("8시간 예상 노출량", "Projected 8 h dose"),
    "dose.remaining": ("100 %까지 남은 시간", "Time to 100 %"),
    "dose.las": ("LAS", "LAS"),
    "dose.laeq": ("LAeq", "LAeq"),
    "dose.elapsed": ("경과 시간", "Elapsed"),
    "dose.criterion": (
        "기준 {lc:.0f} dBA · {hours:.0f} h · 교환율 {q:.0f} dB · 문턱 {thr:.0f} dBA · A 가중 Slow",
        "Criterion {lc:.0f} dBA · {hours:.0f} h · exchange rate {q:.0f} dB · threshold {thr:.0f} dBA · A-weighted Slow",
    ),
    "dose.disclaimer": (
        "참고용 추정치입니다. 법적 효력이 있는 노출 평가에는 인증된 개인 소음 노출계를 쓰세요.",
        "Indicative estimate only. Use a certified personal noise dosimeter for compliance.",
    ),
    "dose.niosh": ("NIOSH REL (85 dBA, 3 dB)", "NIOSH REL (85 dBA, 3 dB)"),
    "dose.osha": ("OSHA PEL (90 dBA, 5 dB)", "OSHA PEL (90 dBA, 5 dB)"),
    # 알림
    "alert.settings": ("알림 설정", "Alert settings"),
    "alert.enabled": ("임계치 알림 켜기", "Enable threshold alert"),
    "alert.threshold": ("임계치", "Threshold"),
    "alert.hold": ("유지 시간", "Hold time"),
    "alert.sound": ("소리로 알림", "Play a sound"),
    "alert.help": (
        "측정 중 순간 레벨(측정 화면의 가중치·응답)이 임계치를 유지 시간 이상 넘으면 알립니다. "
        "임계치보다 {hyst:.0f} dB 낮아지면 해제됩니다.",
        "Alerts when the current level (meter weighting/response) stays above the threshold for the hold time. "
        "Clears when it falls {hyst:.0f} dB below the threshold.",
    ),
    "alert.state.off": ("알림 꺼짐", "Alerts off"),
    "alert.state.idle": ("감시 중 · 임계치 {thr:.1f} dB", "Watching · threshold {thr:.1f} dB"),
    "alert.state.active": ("임계치 초과 중!", "Above threshold!"),
    "alert.banner": (
        "임계치 초과: {level:.1f} dB ≥ {thr:.1f} dB",
        "Above threshold: {level:.1f} dB ≥ {thr:.1f} dB",
    ),
    "alert.log": ("알림 기록 (이번 실행)", "Alert log (this run)"),
    "alert.col.time": ("시작 시각", "Started"),
    "alert.col.start": ("시작 레벨", "Start level"),
    "alert.col.max": ("최대 레벨", "Max level"),
    "alert.col.duration": ("지속", "Duration"),
    "alert.ongoing": ("진행 중", "ongoing"),
    "alert.clear": ("기록 지우기", "Clear log"),
    "alert.message": ("임계치 초과 알림: {level:.1f} dB", "Threshold alert: {level:.1f} dB"),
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
