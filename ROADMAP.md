# ROADMAP

단계별 개발 계획과 진행 상황. 설계·규칙은 [CLAUDE.md](CLAUDE.md), 실행 방법은 [README.md](README.md)를 따른다.

- 완료 항목은 `[x]`, 미완료는 `[ ]`로 표시한다.
- 각 단계의 **완료 기준**을 만족해야 다음 단계로 넘어간다.
- 마지막 갱신: 2026-12-07

## 진행 요약

| 단계 | 내용 | 상태 |
|---|---|---|
| 0 | 착수 전 결정 (`[가정]` 확정) | ⏳ 확인 대기 |
| 1 | MVP: CLI + 기본 GUI | ✅ 완료 (2026-12-07) |
| 2 | 보정·저장 | 🔶 구현 완료, 실측 검증 대기 |
| 3 | 분석 | 🔶 구현 완료, 실측 검증 대기 |
| 4 | 확장 (요청 시) | ⬜ 미정 |

---

## 0. 착수 전 결정

CLAUDE.md의 `[가정]` 항목. 현재 구현은 아래 값을 쓰고 있으며, 확정되면 CLAUDE.md에서 `[가정]` 표시를 지운다.

- [ ] Python 3.12+ (`.python-version`에 3.12 고정)
- [ ] 패키지 관리 uv
- [ ] 진입점 `dbmeter = "dbmeter.ui.cli:app"`
- [ ] UI 갱신 주기 10 Hz
- [ ] 데스크톱 전용 (모바일 범위 밖)
- [ ] 보정 기본 오프셋 120 dB (디지털 RMS 1.0 = 120 dB SPL) — Phase 1에서 새로 생긴 가정
- [ ] Lmin 워밍업: 측정 시작 후 5τ 동안 Lmin 제외 (Fast 0.625 s, Slow 5 s) — Phase 1에서 새로 생긴 가정

---

## Phase 1 — MVP (CLI + 기본 GUI) ✅

### 1-1. 프로젝트 골격
- [x] `pyproject.toml`, `src/dbmeter/` 레이아웃, `uv.lock`
- [x] ruff(lint+format), mypy strict, pytest, pytest-qt 설정
- [x] `hardware` 마커 등록, 기본 실행에서 제외
- [x] `.gitignore`, `.gitattributes` (WAV 바이너리 보호, LF 통일)

### 1-2. 도메인 타입·프로토콜 (`core/`)
- [x] `AudioBlock`, `LevelReading` 값 객체
- [x] `Weighting`, `Response` StrEnum
- [x] `AudioSource`, `Stage`, `Sink` Protocol
- [x] `AudioDeviceError`, `AudioFormatError`
- [x] 이벤트 버스 (`EventBus`)

### 1-3. 테스트용 신호원 (`capture/`)
- [x] 사인파, 백색·분홍 잡음, 톤 버스트 생성기
- [x] `SyntheticSource` (실시간·반복 재생 옵션)
- [x] `FileSource` (WAV, 다채널→모노, 48 k/44.1 kHz만 허용)

### 1-4. 주파수 가중치 (`dsp/weighting.py`)
- [x] IEC 61672-1 아날로그 원형 → `bilinear_zpk` → SOS, 1 kHz 0 dB 정규화
- [x] 블록 간 필터 상태(`zi`) 보존
- [x] 테스트: 10 Hz~20 kHz Class 1 허용오차, 4 kHz 이하 해석식 대비 0.1 dB, 블록 크기 독립성

### 1-5. 시간 가중치 (`dsp/time_weighting.py`)
- [x] Fast(0.125 s), Slow(1.0 s) 지수 평균
- [x] 테스트: 감쇠율 Fast 34.7 dB/s, Slow 4.3 dB/s, 블록 크기 독립성

### 1-6. 지표 계산 (`dsp/metrics.py`)
- [x] SPL, Leq(O(1) 누적), Lmax, Lmin, Peak(Z)
- [x] 블록 크기와 무관하게 0.1 s 간격 판독값 발행
- [x] 리셋, 오프셋 변경(리셋 불필요)
- [x] 테스트: 1 kHz 94 dB ±0.1 dB, 블록 크기 256~8192 결과 동일

### 1-7. 파이프라인 조립 (`app/`)
- [x] Composition Root (`pipeline.py`), 설정 (`config.py`, `DBMETER_*` 환경 변수)
- [x] 처리 스레드 실행·제어 (`session.py`): 리셋·가중치 변경을 블록 경계에서 적용
- [x] 통합 테스트: 합성 신호·WAV → 파이프라인 → Sink

### 1-8. 마이크 캡처 (`capture/sounddevice_source.py`)
- [x] 콜백은 미리 할당한 링 버퍼에 복사만 (할당·I/O·로깅 없음)
- [x] 처리 지연 시 밀린 블록 폐기·경고, 장치 오류 → `AudioDeviceError`
- [x] hardware 테스트 통과 (Windows, 노트북 내장 마이크)

### 1-9. CLI (`ui/cli.py`)
- [x] `devices`, `cli`, `gui` 명령
- [x] 옵션: 가중치, 응답, 장치, 오프셋, 파일 입력, 합성 신호, 측정 시간

### 1-10. GUI 기반 (`ui/qt/`)
- [x] 처리 스레드 → Qt Signal 브리지 (`bridge.py`, Phase 2에서 `controller.py`로 대체)
- [x] `MeterViewModel`: 측정 주기와 분리된 10 Hz 화면 갱신, 사용자 명령은 즉시 반영
- [x] ViewModel 단위 테스트 (pytest-qt)

### 1-11. GUI 화면
- [x] 메인 계기판: 큰 숫자, 아날로그 게이지, 색 구간(70/85 dB, 설정값)
- [x] 가중치(A/C/Z)·응답(Fast/Slow) 토글, Leq·Max·Min·Peak 카드, Peak Hold
- [x] 시작/정지/리셋
- [x] 실시간 차트 (30/60/300 s)
- [x] 테스트: 300 s 이력에서 화면 갱신 16 ms 미만

### 1-12. 기준 WAV 회귀 세트 (`tests/data/`)
- [x] 기준 WAV 5종 (1 kHz 94 dB 48 k/44.1 k, 분홍 잡음, 톤 버스트, 다중 톤)
- [x] 기대값 `expected.json`, 생성 스크립트 `make_reference.py`
- [x] 회귀 테스트 (허용오차 0.01 dB)

**완료 기준 충족 (2026-12-07):** pytest 93 passed, hardware 2 passed, ruff·mypy 통과.

### Phase 1 후속 과제
- [ ] 가중치 필터 고역 처짐 보정 (48 kHz에서 10 kHz -1.2 dB, 16 kHz -6.2 dB. Class 1 안이지만 정확도 목표상 개선 필요)
- [ ] `test_weighting.py`의 Class 1 허용오차 표를 IEC 61672-1:2013 표 3 원문과 대조
- [x] WSL 실행 절차 검증: CLI·pytest·hardware 테스트 (2026-12-07, Ubuntu 26.04)
- [x] WSL ALSA `pulse` 장치 첫 시작 실패(PaErrorCode -9987) → 스트림 시작 재시도 추가
- [ ] WSL에서 GUI 창 표시 확인
- [ ] 보정 오프셋을 별도 Stage로 분리할지 결정 (현재 미터 내부에서 dB로 더함, CLAUDE.md 3.4와 다름)

---

## Phase 2 — 보정·저장

### 2-1. 보정 프로필 (`calibration/profile.py`)
- [x] `CalibrationProfile` pydantic 모델 (device_id, mic_name, sample_rate, offset_db, band_corrections, created_at, reference)
- [x] platformdirs 사용자 데이터 디렉터리에 JSON 저장·로드 (원자적 쓰기, `DBMETER_HOME` 재정의)
- [x] 장치 식별자 `호스트API:이름` + 샘플레이트별 프로필, 내보내기·가져오기

### 2-2. 보정기 (`calibration/calibrator.py`, `app/calibration_run.py`)
- [x] 자동 보정: 교정기 94/114 dB @ 1 kHz를 N초 측정(1 s 안정화 후, Z/Fast 고정), 표준편차 0.2 dB 초과 시 실패
- [x] 수동 보정: 기준 계측기 값 입력(또는 N초 측정), ±50 dB 제한
- [x] 장치 변경 감지 → 보정 여부 확인 (CLI 경고, GUI 질문)

### 2-3. 저장소 (`storage/`)
- [x] `repository.py` Protocol
- [x] `sqlite_repo.py`: 세션 메타데이터 + 1초 요약 (WAL, 비정상 종료 세션 복구)
- [x] Storage Sink (`recorder.py`): 구간 에너지로 정확한 1초 Leq, 가중치·응답 변경 시 세션 분리
- [x] `export.py`: CSV 내보내기
- [x] CLI `sessions list/show/export/delete`

### 2-4. 설정
- [x] 테마(라이트/다크), 표시 하한, 갱신 주기, 색 구간, 언어(한/영)
- [x] 설정 파일 저장·로드 (우선순위: 명령줄 > `DBMETER_*` > settings.json > 기본값, 손상 시 기본값)

### 2-5. GUI
- [x] 보정 화면 (자동/수동 보정, 진행률, 프로필 내보내기·불러오기·초기화) — 장치 선택은 설정 화면
- [x] 기록 화면 (세션 목록·상세 차트·통계·CSV 내보내기·삭제)
- [x] 설정 화면 (입력 장치, 샘플레이트, WASAPI 단독 모드, 기록 여부, 테마, 언어, 표시값)
- [x] OS 오디오 처리(AGC, 노이즈 억제)를 끌 수 없을 때 경고 표시 (WASAPI 단독 모드가 아닐 때)
- [x] 미보정 장치 배너 + 보정 화면 바로가기
- [x] ViewModel 테스트, 창 전체 통합 테스트 (합성 신호로 측정→기록→자동 보정)

**완료 기준:** 보정 후 기준 계측기 대비 ±2 dB(A) 이내 (실측 확인)
- [ ] 기준 계측기(또는 교정기)로 실측 검증 — 사용자 확인 필요

### 2-6. macOS·Windows 공통 GUI
- [x] 모든 OS에서 Fusion 스타일 + 테마 팔레트 고정 (OS 다크/라이트 모드가 섞이지 않음)
- [x] 게이지 글꼴을 픽셀 단위로 지정 (macOS 72 dpi / Windows 96 dpi 크기 차이 제거)
- [x] WASAPI 단독 모드 설정은 Windows에서만 표시
- [x] 마이크 권한 차단(입력이 전부 0) 감지 → GUI 배너·CLI 경고, OS별 권한 위치 안내
- [x] README macOS 실행 방법, OS별 데이터 위치
- [ ] macOS 실기 확인: `uv sync`, `pytest`, `pytest -m hardware`, GUI 측정·보정 — 사용자 확인 필요

### Phase 2 후속 과제
- [ ] 언어 변경은 재시작 후 적용 (현재 화면 문자열은 시작 시 한 번 만듦)
- [ ] 자동 보정 기본값 `[가정]` 확정: 측정 5 s, 안정화 1 s
- [ ] WASAPI 단독 모드 실측: 다른 앱이 장치를 쓰는 중이면 열기 실패 → 안내 문구 확인

---

## Phase 3 — 분석

- [x] Impulse 응답 (상승 35 ms / 하강 1.5 s) — 톤 버스트 -3.6/-8.8/-12.6 dB, 블록 크기 무관 테스트
- [x] L10 / L50 / L90 (1초 Leq 기반, 0.1 dB 히스토그램, 블록 크기 무관) — 측정·CLI·기록 화면
- [x] FFT 스펙트럼, IEC 61260-1 1/1·1/3 옥타브 밴드 (`dsp/spectrum.py`, `SpectrumFrame`)
  - 1/3·1/1 각각 Butterworth 6차 필터 뱅크 (1/3 세 개 합성은 +0.13 dB 오차로 채택 안 함)
  - FFT 8192점 Hann, 지배 주파수는 Hann 3점 보간 + 스캘럽 손실 보정(±0.1 dB)
- [x] 보정 프로필 `band_corrections` 적용 (밴드·FFT·지배 주파수, 1/3 값이 없으면 1/1 값)
- [x] 도시미터: NIOSH(85 dBA, 3 dB), OSHA(90 dBA, 5 dB) 전략 객체 (`dsp/dosimeter.py`)
- [x] 임계치 알림 Sink (시각·소리) — `app/alerts.py`, 유지 시간·1 dB 히스테리시스
- [x] GUI: 스펙트럼, 스펙트로그램, 도시미터, 알림 화면 (탭 8개), 측정 화면 알림 배너·L10/L50/L90 카드
- [x] CLI: L10/L50/L90 표시, `--alert-db`/`--alert-hold`, `-r impulse`, `sessions show`의 LN

**완료 기준**: 합성 신호 테스트 통과 (236개), 실제 마이크로 GUI 분석 화면 확인 — 사용자 확인 필요

### Phase 3 후속 과제
- [ ] 1/3·1/1 필터 응답을 IEC 61260-1:2014 표 1(Class 1 허용 범위)과 대조하는 테스트
- [ ] 나이퀴스트 근처 밴드(48 kHz의 16·20 kHz) 형상 왜곡 확인 (현재 상단 경계 0.95·Nyquist 넘는 밴드는 제외)
- [ ] Impulse 응답일 때 옥타브 밴드는 Fast로 평균함 — 밴드별 Impulse가 필요한지 결정
- [ ] 도시미터 주의 구간 50 % `[가정]` 확정
- [ ] 스펙트로그램 색 범위(표시 하한 ~ +70 dB) `[가정]`: 설정값으로 둘지 결정

---

## Phase 4 — 확장 (요청 시)

- [ ] PDF 리포트
- [ ] 웹 대시보드 (FastAPI + WebSocket)
- [ ] 패키징 (PyInstaller)
