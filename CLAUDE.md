# CLAUDE.md — 데시벨 측정기 (dbmeter)

이 파일은 Claude Code가 이 저장소에서 작업할 때 따르는 규칙과 맥락이다.
참고 제품: Decibel X(SkyPaw). 기능·GUI는 참고하되 **정확도(보정)와 표준 준수**로 차별화한다.
`[가정]` 표시는 아직 확정되지 않은 결정이다. 확정되면 표시를 지운다.

---

## 1. 프로젝트 목표

- 마이크 입력으로 음압 레벨(dB SPL)을 실시간 측정하는 데스크톱 소음 측정기.
- 목표 정확도: 보정 후 기준 계측기 대비 **±2 dB(A) 이내** (IEC 61672-1 Class 2 수준을 지향, 인증 제품은 아님).
- 1차 플랫폼: 데스크톱(Windows/macOS/Linux). `[가정]` 모바일은 범위 밖.
- 비목표: 법적 효력이 있는 계측, 클라우드 동기화, 결제/구독.

## 2. 기술 스택

| 용도 | 선택 |
|---|---|
| 언어 | Python 3.12+ `[가정]` |
| 패키지/가상환경 | uv `[가정]` |
| 오디오 캡처 | sounddevice (PortAudio) |
| 파일 입출력 | soundfile |
| DSP | numpy, scipy.signal |
| 설정·데이터 검증 | pydantic v2, pydantic-settings |
| 저장 | SQLite (표준 라이브러리 sqlite3) |
| GUI | PySide6 + pyqtgraph |
| CLI | typer + rich |
| 품질 | ruff(lint+format), mypy(strict), pytest, pytest-qt |

새 의존성을 추가하기 전에 표준 라이브러리나 위 목록으로 해결되는지 먼저 확인한다.

## 3. 아키텍처

### 3.1 원칙

1. **파이프라인**: `AudioSource → Stage* → Sink*`. 각 역할은 `typing.Protocol`로 정의한다.
2. **의존성 역전**: 도메인(`core`, `dsp`, `calibration`)은 GUI·저장소·오디오 장치를 import하지 않는다.
3. **조립은 한 곳에서만**: `app/pipeline.py`(Composition Root)에서 구체 클래스를 연결한다. 다른 모듈에서 구체 구현을 직접 생성하지 않는다.
4. **실시간 경로 분리**: 오디오 콜백은 블록을 `queue`에 넣기만 한다. DSP·저장·UI는 콜백 밖에서 처리한다. 콜백 안에서 할당, I/O, 로깅, 락 금지.
5. **블록 단위 벡터화**: 샘플 단위 Python 루프 금지. 필터 상태(`zi`)를 보존해 블록 경계에서 연속성을 유지한다.
6. **보정은 데이터**: 기기·마이크별 보정값은 코드가 아닌 프로필 파일(JSON)로 관리한다.

### 3.2 핵심 인터페이스

```python
# core/types.py
@dataclass(frozen=True, slots=True)
class AudioBlock:
    samples: npt.NDArray[np.float32]  # mono, -1.0..1.0
    sample_rate: int
    t0: float  # 블록 시작 시각(monotonic, s)


@dataclass(frozen=True, slots=True)
class LevelReading:
    t: float
    spl: float  # 시간가중 순간값 dB
    leq: float
    lmax: float
    lmin: float
    peak: float  # dB, 비가중 순시 최대
    weighting: Weighting  # A | C | Z
    response: Response  # FAST | SLOW | IMPULSE


# core/protocols.py
class AudioSource(Protocol):
    def blocks(self) -> Iterator[AudioBlock]: ...
    def close(self) -> None: ...


class Stage(Protocol):
    def process(self, block: AudioBlock) -> AudioBlock: ...
    def reset(self) -> None: ...


class Sink(Protocol):
    def on_reading(self, reading: LevelReading) -> None: ...
```

### 3.3 모듈 구성

```
src/dbmeter/
  core/          types.py, protocols.py, events.py (단순 이벤트 버스)
  capture/       sounddevice_source.py, file_source.py, synthetic_source.py(테스트용 사인/노이즈)
  dsp/           weighting.py, time_weighting.py, metrics.py, spectrum.py, dosimeter.py
  calibration/   profile.py, calibrator.py
  storage/       repository.py(Protocol), sqlite_repo.py, export.py(CSV)
  app/           pipeline.py, config.py, session.py
  ui/
    cli.py
    qt/          main_window.py, widgets/(gauge, chart, spectrum, ...), viewmodels/
tests/
  unit/  integration/  data/(기준 WAV)
```

### 3.4 데이터 흐름

```
[Mic callback] → Queue → Weighting → TimeWeighting → CalibrationOffset → Metrics → LevelReading
                    └──→ Spectrum(FFT/옥타브) ─────────────────────────────────→ SpectrumFrame
LevelReading/SpectrumFrame → EventBus → {UI Sink, Storage Sink, Alert Sink, Dosimeter}
```

- GUI는 **ViewModel**을 통해서만 데이터를 받는다. 위젯은 DSP를 직접 호출하지 않는다.
- Qt 스레드 경계: 처리 워커는 `QThread`(또는 일반 스레드)에서 돌고, UI 갱신은 Qt Signal로만 전달한다.
- UI 갱신 주기는 측정 주기와 분리한다(기본 10 Hz `[가정]`).

## 4. DSP·표준 규칙

- **주파수 가중치(A/C/Z)**: IEC 61672-1 아날로그 원형(극 20.6, 107.7, 737.9, 12194 Hz)을 `scipy.signal.bilinear_zpk`로 디지털화 → SOS로 사용. 1 kHz에서 0 dB로 정규화. 샘플레이트는 48 kHz 기본, 44.1 kHz 허용.
- **시간 가중치**: 제곱 신호의 지수 평균. τ = Fast 0.125 s, Slow 1.0 s, Impulse 0.035 s(상승)/1.5 s(하강).
- **Leq**: 제곱합과 샘플 수만 누적(O(1) 메모리). `Leq = 10·log10(mean(p²)/p0²)`.
- **Peak**: 가중치 무관(Z 또는 C) 순시 절대 최대.
- **통계 레벨**: L10, L50, L90은 1초 단위 값을 기반으로 계산.
- **옥타브 분석**: IEC 61260-1 기준 1/1·1/3 옥타브 밴드(base-10 중심 주파수).
- **도시미터**: 전략 객체로 기준 분리. NIOSH(85 dBA, 8 h, 교환율 3 dB), OSHA(90 dBA, 8 h, 교환율 5 dB).
- **dB 계산**: `log10(0)` 방지를 위해 `np.maximum(x, 1e-20)` 등 하한 사용. 표시 하한은 설정값.
- 수식·상수를 바꾸면 해당 표준 조항을 주석에 남기고 테스트를 함께 갱신한다.

## 5. 보정 (차별화 핵심)

- `CalibrationProfile`: `device_id`, `mic_name`, `sample_rate`, `offset_db`, 선택적 `band_corrections`(옥타브 밴드별 dB), `created_at`, `reference`(교정기/기준 계측기 정보).
- 자동 보정: 교정기 신호(94 dB 또는 114 dB SPL @ 1 kHz)를 N초 측정 → `offset = 기준값 − 측정값`. 측정 중 표준편차가 0.2 dB를 넘으면 실패 처리 `[가정]`.
- 수동 보정: 기준 계측기 값을 입력해 오프셋 계산. ±50 dB 범위 제한.
- 프로필은 사용자 데이터 디렉터리(`platformdirs`)에 JSON으로 저장. 장치가 바뀌면 사용자에게 보정 여부를 묻는다.
- OS 오디오 처리(AGC, 노이즈 억제)는 가능한 한 끈다. 끌 수 없는 환경이면 UI에 경고를 표시한다.

## 6. GUI 화면 (Decibel X 참고)

| 화면 | 내용 | 단계 |
|---|---|---|
| 메인 계기판 | 큰 숫자 dB, 아날로그 게이지, 가중치/응답속도 토글, Leq·Max·Min·Peak 카드, Peak Hold, 시작/정지/리셋 | 1 |
| 실시간 차트 | 최근 N초(30/60/300 s) 레벨 시계열(pyqtgraph) | 1 |
| 보정 | 장치 선택, 자동/수동 보정, 프로필 저장·불러오기 | 2 |
| 기록 | 세션 목록, 세션 상세(차트·통계), CSV 내보내기, 삭제 | 2 |
| 스펙트럼 | FFT 그래프, 1/1·1/3 옥타브 막대, 지배 주파수 | 3 |
| 스펙트로그램 | 시간-주파수 히트맵 | 3 |
| 도시미터 | 누적 노출량 %, 예상 허용 시간, 기준 선택 | 3 |
| 알림 | 임계치 설정, 초과 시 시각·소리 알림 | 3 |
| 설정 | 테마(라이트/다크), 표시 하한, 갱신 주기, 언어(한/영) | 2 |

GUI 규칙:
- 위젯은 상태를 갖지 않고 ViewModel 속성을 그린다.
- 색 구간(예: <70 녹색, 70~85 노랑, >85 빨강)은 설정값으로 둔다.
- 메인 계기판은 측정 중 60 fps 미만이어도 되지만 UI 스레드를 16 ms 이상 막지 않는다.

## 7. 단계별 기능 범위

1. **MVP (CLI + 기본 GUI)**: 마이크 캡처, A/C/Z, Fast/Slow, SPL·Leq·Lmax·Lmin·Peak, 메인 계기판, 실시간 차트.
2. **보정·저장**: 보정 모듈, SQLite 세션 저장(1초 요약 + 메타데이터), CSV 내보내기, 설정 화면.
3. **분석**: FFT/옥타브, 스펙트로그램, Impulse 응답, L10/L50/L90, 도시미터, 임계치 알림.
4. **확장** `[가정]`: PDF 리포트, 웹 대시보드(FastAPI + WebSocket), 패키징(PyInstaller).

현재 단계 밖의 기능은 요청이 없으면 구현하지 않는다.

## 8. 코딩 컨벤션

- `src/` 레이아웃, 절대 import.
- 모든 공개 함수·메서드에 타입 힌트, `mypy --strict` 통과.
- 값 객체는 `@dataclass(frozen=True, slots=True)`, 외부 입력(설정·프로필 파일)은 pydantic 모델.
- 열거값은 `enum.StrEnum`. 매직 문자열 금지.
- 상속보다 Protocol + 합성. 새 Stage/Sink는 Protocol만 만족하면 된다.
- 단위는 이름에 표기: `tau_s`, `offset_db`, `freq_hz`.
- numpy 배열 dtype은 `float32`(오디오)·`float64`(누적 통계)로 명시.
- 로깅은 `logging` 모듈, 오디오 콜백 내부 로깅 금지.
- 예외: 장치 오류는 `capture` 계층에서 도메인 예외(`AudioDeviceError`)로 변환.
- 주석·docstring은 한국어 허용, 식별자는 영어.

## 9. 테스트 규칙

- DSP는 **합성 신호로 검증**: 1 kHz 사인 94 dB 기준에서 레벨 ±0.1 dB, 가중치 응답은 IEC 61672-1 표의 주파수별 값과 허용오차 비교.
- 시간 가중치: 톤 버스트 응답이 표준 감쇠율(Fast 34.7 dB/s, Slow 4.3 dB/s)과 일치하는지 확인.
- 블록 크기를 바꿔도(256~8192) 결과가 같아야 한다(필터 상태 연속성 테스트).
- 실제 마이크가 필요한 테스트는 `@pytest.mark.hardware`로 분리, 기본 실행에서 제외.
- GUI는 pytest-qt로 ViewModel 위주로 테스트.
- 버그 수정 시 재현 테스트를 먼저 추가.

## 10. 명령어

```bash
uv sync                                   # 의존성 설치
uv run dbmeter cli                        # CLI 측정
uv run dbmeter gui                        # GUI 실행
uv run dbmeter devices                    # 오디오 입력 장치 목록
uv run pytest                             # 테스트 (hardware 제외)
uv run pytest -m hardware                 # 실제 마이크 테스트
uv run ruff check . && uv run ruff format --check .
uv run mypy src
```

`[가정]` 진입점은 `pyproject.toml`의 `[project.scripts] dbmeter = "dbmeter.ui.cli:app"`.

## 11. 작업 시 지켜야 할 것

- 변경 전 관련 테스트를 확인하고, 변경 후 lint·type·test를 통과시킨다.
- DSP 수식, 보정 로직, 표준 상수를 바꿀 때는 PR 설명에 근거(표준 조항·논문)를 적는다.
- 측정 정확도에 영향을 주는 변경은 기준 WAV 회귀 테스트(`tests/data/`)를 반드시 실행한다.
- 오디오 콜백, 스레드 경계, 필터 상태 관련 코드는 작은 단위로 변경한다.

## 12. 참고 자료

- IEC 61672-1:2013 (사운드 레벨 미터), IEC 61260-1:2014 (옥타브 필터)
- NIOSH REL / OSHA 29 CFR 1910.95 (소음 노출)
- Decibel X 분석 보고서: https://claude.ai/artifact/Ut3yR8515zmr6V9eYwX5Ur
- JMIR mHealth uHealth 2023, 스마트폰 소음 앱 정확도 연구 (PMC10686533)
