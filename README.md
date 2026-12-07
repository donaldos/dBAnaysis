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

보정 전 기본 오프셋은 120 dB(디지털 RMS 1.0 = 120 dB SPL)이다. 실제 값과 맞추려면
`--offset-db` 옵션이나 `DBMETER_OFFSET_DB` 환경 변수로 조정한다. 정식 보정 기능은 Phase 2에서 제공한다.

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
