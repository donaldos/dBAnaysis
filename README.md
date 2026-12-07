# dbmeter

마이크 입력으로 음압 레벨(dB SPL)을 실시간 측정하는 데스크톱 소음 측정기.
개발 규칙과 설계는 [CLAUDE.md](CLAUDE.md)를 따른다.

```bash
uv sync
uv run dbmeter devices        # 입력 장치 목록
uv run dbmeter cli            # 터미널 측정
uv run dbmeter gui            # GUI
uv run pytest                 # 테스트 (hardware 제외)
```

## 아이콘으로 실행

한 번 설치하면 이후에는 아이콘 더블클릭으로 GUI가 열린다. uv와 이 저장소가 PC에 있어야 하며,
첫 실행은 `uv sync` 때문에 조금 오래 걸린다. 코드를 업데이트(`git pull`)해도 다시 설치할 필요 없다.

| OS | 설치 (최초 1회) | 결과 |
|---|---|---|
| Windows | `powershell -ExecutionPolicy Bypass -File launchers\windows\install_shortcut.ps1` | 바탕화면·시작 메뉴에 `dbmeter` 바로가기 (콘솔 창 없음) |
| macOS | `bash launchers/macos/install_app.sh` | `~/Applications/dbmeter.app` (Dock에 끌어다 두면 편함) |

- 실행에 실패하면 오류 창에 로그 끝부분이 표시된다.
  로그: Windows `%LOCALAPPDATA%\dbmeter\launcher.log`, macOS `~/Library/Logs/dbmeter-launcher.log`.
- macOS는 처음 측정할 때 **dbmeter.app**의 마이크 권한을 묻는다. 거부했다면
  시스템 설정 → 개인정보 보호 및 보안 → 마이크에서 켠다.
- macOS 앱은 저장소 위치와 uv 경로를 기억하므로, 저장소를 옮기면 설치 스크립트를 다시 실행한다.
- 아이콘은 `uv run python scripts/make_icons.py`로 다시 만들 수 있다.

## 보정

보정 전 기본 오프셋은 120 dB(디지털 RMS 1.0 = 120 dB SPL)이므로 표시값이 실제와 크게 다를 수 있다.
장치(호스트 API + 이름)·샘플레이트별로 보정 프로필을 저장해 두면 측정 때 자동 적용된다.
GUI의 **보정** 탭이나 CLI에서 할 수 있다.

```bash
# 음향 교정기(94/114 dB @ 1 kHz)를 마이크에 끼우고 켠 뒤
uv run dbmeter calibrate auto --reference 94 -t 5

# 기준 계측기와 같은 소리를 동시에 측정해 값 맞추기 (가중치를 같게)
uv run dbmeter calibrate manual --reference 62.3 -t 10 -w a
uv run dbmeter calibrate manual --reference 62.3 --measured 58.1   # 이미 잰 값이 있으면

uv run dbmeter calibrate show                # 저장된 프로필
uv run dbmeter calibrate export p.json       # 다른 PC로 옮기기 / import p.json
uv run dbmeter calibrate reset               # 현재 장치 보정 삭제
```

- 자동 보정은 1초 안정화 후 측정하며, 표준편차가 0.2 dB를 넘으면 실패 처리한다.
- 한 번에 바꿀 수 있는 보정량은 ±50 dB이다.
- Windows에서는 설정의 **WASAPI 단독 모드**를 켜면 OS 오디오 처리(AGC·잡음 억제)를 거치지 않는다.
  단독 모드가 아니면 측정 화면에 경고가 표시된다.
- `--offset-db`나 `DBMETER_OFFSET_DB`를 주면 프로필보다 우선한다 (임시 확인용).

## 측정 기록

측정은 기본적으로 1초 요약(Leq·Lmax·Lmin·Peak) 단위로 SQLite에 저장된다 (`--no-record`나 설정에서 끔).

```bash
uv run dbmeter sessions list
uv run dbmeter sessions show 3                   # L10/L50/L90 포함
uv run dbmeter sessions export 3 out.csv
uv run dbmeter sessions delete 3
```

## 분석 기능

| 기능 | 위치 | 내용 |
|---|---|---|
| Impulse 응답 | 측정 탭 / `-r impulse` | IEC 60651 Impulse: 상승 35 ms, 하강 1.5 s(2.9 dB/s) |
| L10 / L50 / L90 | 측정 탭·CLI·기록 | 측정 시작 후 완료된 1초 Leq 기준 (nearest-rank) |
| 스펙트럼 | 스펙트럼 탭 | IEC 61260-1 1/3·1/1 옥타브(Butterworth 6차, 순간·Leq), FFT(8192점 Hann), 지배 주파수 |
| 스펙트로그램 | 스펙트로그램 탭 | 최근 30초, 로그 주파수 192칸 |
| 도시미터 | 도시미터 탭 | NIOSH REL(85 dBA, 3 dB)·OSHA(90 dBA, 5 dB) 노출량·TWA·8시간 예상·남은 시간. 측정 설정과 무관하게 A 가중·Slow |
| 임계치 알림 | 알림 탭 / `--alert-db` | 순간 레벨이 임계치를 유지 시간 이상 넘으면 배너·소리, 1 dB 아래로 내려가면 해제 |

```bash
uv run dbmeter cli -r impulse
uv run dbmeter cli --alert-db 85 --alert-hold 1    # 85 dB를 1초 이상 넘으면 경고·벨
```

- 보정 프로필의 `band_corrections`(공칭 중심 주파수 문자열 → dB, 예: `{"1000": -0.5, "8000": 1.2}`)는
  옥타브 밴드·FFT 표시에 적용된다. 1/3 밴드에 값이 없으면 그 밴드를 포함하는 1/1 옥타브 값을 쓴다.
- 도시미터 값은 참고용 추정치다. 법적 노출 평가에는 인증된 개인 소음 노출계를 쓴다.

## 데이터 위치

| 내용 | Windows | macOS | Linux |
|---|---|---|---|
| 설정 `settings.json` | `%LOCALAPPDATA%\dbmeter\` | `~/Library/Application Support/dbmeter/` | `~/.config/dbmeter/` |
| 보정 프로필 `profiles/*.json`, 기록 `sessions.db` | `%LOCALAPPDATA%\dbmeter\` | `~/Library/Application Support/dbmeter/` | `~/.local/share/dbmeter/` |

`DBMETER_HOME`을 지정하면 그 아래 `config/`, `data/`를 쓴다. GUI 설정 탭 아래에 실제 데이터 폴더가 표시된다.

## macOS에서 실행

GUI·CLI 코드는 Windows와 같다. 화면은 모든 OS에서 Qt Fusion 스타일과 자체 테마 색을 써서 똑같이 보인다.
macOS 차이는 아래와 같다.

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh   # 또는 brew install uv
git clone <저장소> && cd dBAnalysis
uv sync
uv run dbmeter devices     # 호스트 API가 'Core Audio'인 장치가 나온다
uv run dbmeter gui
```

- **마이크 권한**: 처음 측정할 때 macOS가 *실행한 앱*(터미널, iTerm, VS Code 등)에 마이크 권한을 묻는다.
  거부하면 오류 없이 **0으로 채운 신호**가 들어와 값이 아주 낮게 표시된다.
  이 경우 dbmeter가 2초 안에 "마이크 입력이 완전히 무음(0)" 경고를 띄운다.
  - 해결: 시스템 설정 > 개인정보 보호 및 보안 > 마이크에서 해당 앱을 켜고 **그 앱을 다시 시작**한다.
  - 권한 창을 다시 띄우려면 `tccutil reset Microphone` (모든 앱의 마이크 권한 초기화).
- **OS 오디오 처리**: Core Audio 직접 입력에는 macOS 음성 처리(Voice Isolation 등)가 적용되지 않으므로 경고를 띄우지 않는다.
  설정의 'WASAPI 단독 모드'는 Windows 전용이라 macOS에서는 보이지 않는다.
  MacBook 내장 마이크 배열은 하드웨어 자체 처리가 있을 수 있으므로 반드시 보정하고,
  정확도가 중요하면 USB 측정용 마이크를 쓴다.
- **샘플레이트**: 장치를 열 수 없다는 오류가 나면 'Audio MIDI 설정' 앱에서 입력 장치 포맷을 48,000 Hz로 맞추거나 설정에서 44100 Hz를 고른다.
- **보정 프로필은 OS별로 따로**: 장치 식별자가 `호스트 API:이름`이라 Windows에서 만든 프로필은 macOS 장치와 맞지 않는다.
  같은 마이크라도 OS 드라이버 이득이 다르므로 macOS에서 다시 보정한다 (`calibrate export/import`로 옮길 수는 있다).
- **Windows와 같은 폴더를 공유한다면**(동기화 폴더 등) 가상환경을 분리한다: `export UV_PROJECT_ENVIRONMENT=.venv-mac`.

## WSL에서 실행

WSL2 + WSLg(Windows 11) 환경용. 개발·테스트 용도이며, **정확한 측정은 Windows에서 직접 실행한다.**
WSL의 마이크 입력은 Windows → RDP 오디오 → PulseAudio를 거치므로 리샘플링·처리가 끼어들 수 있다.

> 검증 환경: Ubuntu 26.04 / WSL2 / PortAudio 19.7. CLI 측정, `pytest`(offscreen), `pytest -m hardware`
> 통과 확인. WSL에서 GUI 창 표시는 아직 확인하지 않았다.

### 1. 시스템 패키지 (최초 1회)

```bash
sudo apt update
sudo apt install -y libportaudio2 libasound2-plugins \
    libegl1 libgl1 libxkbcommon-x11-0 libxcb-cursor0 libfontconfig1 libdbus-1-3 \
    fonts-noto-cjk
```

| 패키지 | 용도 |
|---|---|
| `libportaudio2` | 마이크 입력 (sounddevice) |
| `libasound2-plugins` | ALSA → WSLg PulseAudio 연결 (`pulse` 장치를 쓸 때만) |
| `libegl1` ~ `libdbus-1-3` | PySide6 GUI |
| `fonts-noto-cjk` | 한글 글꼴 |

### 2. 가상환경 분리 (중요)

Windows와 같은 폴더(`/mnt/d/...`)를 쓰는 경우, **반드시 WSL 전용 가상환경을 지정한 뒤 `uv sync`를 실행한다.**
지정하지 않으면 uv가 Windows용 `.venv`를 Linux용으로 덮어써서 Windows 쪽 실행이 깨진다
(이 경우 WSL에서 `rm -rf .venv`로 지운 뒤 Windows에서 `uv sync`를 다시 실행해 복구한다).

```bash
echo 'export UV_PROJECT_ENVIRONMENT=.venv-wsl' >> ~/.bashrc   # 한 번만
source ~/.bashrc
cd /mnt/d/Dev/dBAnalysis
uv sync
```

`.venv-*`는 git에서 제외되어 있다. `/mnt/d`는 파일 I/O가 느리므로, 설치·테스트가 느리면
저장소를 Linux 홈(`~/dev/dBAnalysis`)에 따로 클론해 쓰는 것도 방법이다(이때는 환경 변수 불필요).

### 3. 실행

입력 장치는 **`RDPSource`를 권장한다.** PortAudio가 PulseAudio에 직접 연결하는 경로라
ALSA 플러그인을 거치는 `pulse`/`default`보다 안정적이다.

```bash
uv run dbmeter devices             # RDPSource (PulseAudio) 가 보여야 한다
uv run dbmeter cli -d RDPSource
uv run dbmeter gui -d RDPSource    # WSLg로 Windows 바탕화면에 창이 뜬다
uv run dbmeter gui --synthetic     # 마이크 없이 화면 확인

QT_QPA_PLATFORM=offscreen uv run pytest
uv run pytest -m hardware
```

WSLg 오디오 서버는 쓰지 않으면 유휴 상태로 들어가므로 측정 시작 후 첫 값이 나오기까지 1~3초 걸릴 수 있다.

`pulse`/`default` 장치(ALSA 경유)를 쓰려면 아래 설정이 추가로 필요하다. 이 경로는 유휴 후 첫 시작이
`Wait timed out [PaErrorCode -9987]`로 실패하는 경우가 있으며, 프로그램이 자동으로 최대 3회 재시도한다.

```bash
cat > ~/.asoundrc <<'EOF'
pcm.!default { type pulse }
ctl.!default { type pulse }
EOF
```

### 문제 해결

| 증상 | 조치 |
|---|---|
| `Wait timed out [PaErrorCode -9987]` | `-d RDPSource` 사용. `pulse`라면 몇 초 뒤 다시 실행 |
| `측정 대기 중…`에서 값이 안 나옴 | 오디오 서버가 깨어나는 중. 몇 초 기다린다 |
| Windows에서 `uv run`이 갑자기 실패 | WSL에서 환경 변수 없이 `uv sync`를 실행한 경우. 위 2단계의 복구 방법 참고 |
| GUI가 안 뜨거나 종료됨 | `QT_QPA_PLATFORM=xcb uv run dbmeter gui` |
| GUI 테스트가 디스플레이 오류로 실패 | `QT_QPA_PLATFORM=offscreen uv run pytest` |
| `devices`에 입력 장치가 없음 | `sudo apt install pulseaudio-utils` 후 `pactl list short sources`로 확인, Windows 설정 → 개인정보 → 마이크 권한 확인 |
| 값이 Windows 실행과 크게 다름 | 오디오 경로 차이. WSL은 별도 장치로 보고 따로 보정한다(Phase 2) |
