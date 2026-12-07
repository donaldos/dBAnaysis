#!/bin/bash
# dbmeter.app 만들기 (macOS). Finder·Dock·Launchpad에서 더블클릭으로 GUI를 연다.
#
#   bash launchers/macos/install_app.sh            # ~/Applications/dbmeter.app
#   bash launchers/macos/install_app.sh /Applications/dbmeter.app
#
# 앱은 이 저장소 위치와 uv 경로를 기억한다. 저장소를 옮기면 다시 실행한다.
# 실행 로그: ~/Library/Logs/dbmeter-launcher.log
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
APP="${1:-$HOME/Applications/dbmeter.app}"
LOG="$HOME/Library/Logs/dbmeter-launcher.log"
ICON_SRC="$ROOT/src/dbmeter/ui/qt/resources/dbmeter.png"

# Finder에서 연 앱은 셸 PATH를 받지 않으므로 uv 절대 경로를 찾아 둔다
UV="$(command -v uv || true)"
for c in "$HOME/.local/bin/uv" /opt/homebrew/bin/uv /usr/local/bin/uv "$HOME/.cargo/bin/uv"; do
    [[ -n "$UV" ]] && break
    [[ -x "$c" ]] && UV="$c"
done
if [[ -z "$UV" ]]; then
    echo "uv를 찾지 못했다. https://docs.astral.sh/uv/ 에서 설치한 뒤 다시 실행하라." >&2
    exit 1
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# 1) AppleScript 애플릿: 번들 안 run.sh를 실행하고, 실패하면 로그 끝부분을 보여 준다
#    (-e 인자로 넘긴다: 소스 파일은 인코딩에 따라 한글이 깨질 수 있다)
mkdir -p "$(dirname "$APP")"
rm -rf "$APP"
osacompile -o "$APP" \
    -e 'on run' \
    -e '    set runner to quoted form of (POSIX path of (path to me) & "Contents/Resources/run.sh")' \
    -e '    try' \
    -e '        do shell script "/bin/bash " & runner' \
    -e '    on error errMsg' \
    -e '        display dialog "dbmeter를 시작하지 못했습니다." & return & return & errMsg buttons {"확인"} default button 1 with icon stop with title "dbmeter"' \
    -e '    end try' \
    -e 'end run'

# 2) 실행 스크립트 (경로는 printf %q로 셸 안전하게 넣는다)
RUN="$APP/Contents/Resources/run.sh"
{
    echo '#!/bin/bash'
    echo 'export LANG="${LANG:-ko_KR.UTF-8}" PYTHONUTF8=1'
    printf 'cd %q || exit 1\n' "$ROOT"
    printf 'mkdir -p %q\n' "$(dirname "$LOG")"
    printf '%q run dbmeter gui > %q 2>&1 || { tail -n 25 %q >&2; exit 1; }\n' "$UV" "$LOG" "$LOG"
} > "$RUN"
chmod +x "$RUN"

# 3) Info.plist: 마이크 권한 설명(없으면 macOS가 마이크 접근을 막는다), 식별자
PLIST="$APP/Contents/Info.plist"
PB=/usr/libexec/PlistBuddy
"$PB" -c "Delete :NSMicrophoneUsageDescription" "$PLIST" 2>/dev/null || true
"$PB" -c "Add :NSMicrophoneUsageDescription string dbmeter가 소음 레벨을 측정하려면 마이크가 필요합니다." "$PLIST"
"$PB" -c "Set :CFBundleIdentifier io.github.dbmeter.launcher" "$PLIST" 2>/dev/null \
    || "$PB" -c "Add :CFBundleIdentifier string io.github.dbmeter.launcher" "$PLIST"
"$PB" -c "Set :CFBundleName dbmeter" "$PLIST" 2>/dev/null \
    || "$PB" -c "Add :CFBundleName string dbmeter" "$PLIST"

# 4) 아이콘: PNG → icns (애플릿 기본 아이콘 applet.icns를 교체)
if [[ -f "$ICON_SRC" ]]; then
    SET="$TMP/dbmeter.iconset"
    mkdir -p "$SET"
    for n in 16 32 128 256 512; do
        sips -z $n $n "$ICON_SRC" --out "$SET/icon_${n}x${n}.png" >/dev/null
        sips -z $((n * 2)) $((n * 2)) "$ICON_SRC" --out "$SET/icon_${n}x${n}@2x.png" >/dev/null
    done
    iconutil -c icns "$SET" -o "$APP/Contents/Resources/applet.icns"
fi

# 5) Info.plist·리소스를 바꿨으므로 다시 서명(애드혹). Apple Silicon은 서명이 깨지면 실행이 막힌다
codesign --force --deep --sign - "$APP"
touch "$APP"

echo "만들었다: $APP"
echo "Finder에서 열거나 Dock으로 끌어다 놓아라. 처음 측정할 때 마이크 권한을 허용한다."
