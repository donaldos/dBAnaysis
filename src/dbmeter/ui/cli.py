"""명령줄 인터페이스: devices / cli / gui."""

from __future__ import annotations

import logging
import math
import time
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from dbmeter.app.config import MeterSettings
from dbmeter.app.session import LatestReadingSink, MeasurementSession
from dbmeter.core.errors import DbMeterError
from dbmeter.core.types import LevelReading, Response, Weighting

app = typer.Typer(help="dbmeter — 데스크톱 소음 측정기", no_args_is_help=True)
console = Console()


# ------------------------------------------------------------------ 공통 옵션
WeightingOpt = Annotated[
    Weighting | None, typer.Option("--weighting", "-w", help="주파수 가중치", case_sensitive=False)
]
ResponseOpt = Annotated[
    Response | None, typer.Option("--response", "-r", help="시간 가중치", case_sensitive=False)
]
DeviceOpt = Annotated[
    str | None, typer.Option("--device", "-d", help="입력 장치 번호 또는 이름 일부")
]
OffsetOpt = Annotated[
    float | None, typer.Option("--offset-db", help="보정 오프셋(dB): 디지털 RMS 1.0의 SPL")
]
FileOpt = Annotated[
    Path | None,
    typer.Option("--input-file", "-i", help="마이크 대신 오디오 파일 측정", exists=True),
]
SyntheticOpt = Annotated[
    bool, typer.Option("--synthetic", help="마이크 대신 합성 분홍 잡음(약 65 dB) 사용")
]


def _build_settings(
    weighting: Weighting | None,
    response: Response | None,
    device: str | None,
    offset_db: float | None,
    input_file: Path | None,
    synthetic: bool,
) -> MeterSettings:
    """명시된 옵션만 환경 변수·기본값 위에 덮어쓴다."""
    overrides: dict[str, Any] = {}
    if weighting is not None:
        overrides["weighting"] = weighting
    if response is not None:
        overrides["response"] = response
    if device is not None:
        overrides["device"] = int(device) if device.isdigit() else device
    if offset_db is not None:
        overrides["offset_db"] = offset_db
    if input_file is not None:
        overrides["source"] = "file"
        overrides["input_file"] = input_file
    elif synthetic:
        overrides["source"] = "synthetic"
    return MeterSettings(**overrides)


def _fmt(value: float) -> str:
    return "  --.-" if math.isnan(value) else f"{value:6.1f}"


def _render(reading: LevelReading | None, settings: MeterSettings) -> Panel:
    if reading is None:
        return Panel(Text("측정 대기 중…", style="dim"), title="dbmeter")
    spl = reading.spl
    style = (
        "bold red"
        if spl >= settings.zone_danger_db
        else "bold yellow"
        if spl >= settings.zone_warn_db
        else "bold green"
    )
    label = f"dB({reading.weighting.value}) {reading.response.value.upper()}"
    big = Text(f"{max(spl, settings.display_floor_db):5.1f} ", style=style)
    big.append(label, style="dim")

    table = Table.grid(padding=(0, 3))
    for name in ("Leq", "Lmax", "Lmin", "Peak", "경과"):
        table.add_column(name, justify="right")
    table.add_row(*(Text(n, style="dim") for n in ("Leq", "Lmax", "Lmin", "Peak(Z)", "경과")))
    table.add_row(
        _fmt(reading.leq),
        _fmt(reading.lmax),
        _fmt(reading.lmin),
        _fmt(reading.peak),
        time.strftime("%H:%M:%S", time.gmtime(reading.elapsed_s)),
    )
    return Panel(Group(big, table), title="dbmeter", subtitle="Ctrl+C 로 종료")


# ------------------------------------------------------------------ 명령
@app.command()
def devices() -> None:
    """오디오 입력 장치 목록을 표시한다."""
    from dbmeter.capture.sounddevice_source import list_input_devices

    try:
        devs = list_input_devices()
    except DbMeterError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    table = Table("번호", "이름", "호스트 API", "채널", "기본 샘플레이트", "기본")
    for d in devs:
        table.add_row(
            str(d.index),
            d.name,
            d.host_api,
            str(d.max_input_channels),
            f"{d.default_sample_rate:.0f}",
            "✔" if d.is_default else "",
        )
    console.print(table)


@app.command("cli")
def measure(
    weighting: WeightingOpt = None,
    response: ResponseOpt = None,
    device: DeviceOpt = None,
    offset_db: OffsetOpt = None,
    input_file: FileOpt = None,
    synthetic: SyntheticOpt = False,
    duration_s: Annotated[
        float | None, typer.Option("--duration", "-t", help="측정 시간(s). 생략 시 Ctrl+C까지")
    ] = None,
) -> None:
    """터미널에서 실시간 측정한다."""
    settings = _build_settings(weighting, response, device, offset_db, input_file, synthetic)
    sink = LatestReadingSink()
    session = MeasurementSession()
    session.start(settings, [sink])
    period_s = 1.0 / settings.ui_refresh_hz
    started = time.monotonic()
    try:
        with Live(_render(None, settings), console=console, auto_refresh=False) as live:
            while session.running:
                if duration_s is not None and time.monotonic() - started >= duration_s:
                    break
                live.update(_render(sink.latest, settings), refresh=True)
                time.sleep(period_s)
            live.update(_render(sink.latest, settings), refresh=True)
    except KeyboardInterrupt:
        pass
    finally:
        session.stop()
    if session.error is not None:
        console.print(f"[red]측정 오류: {session.error}[/red]")
        raise typer.Exit(1)


@app.command()
def gui(
    weighting: WeightingOpt = None,
    response: ResponseOpt = None,
    device: DeviceOpt = None,
    offset_db: OffsetOpt = None,
    input_file: FileOpt = None,
    synthetic: SyntheticOpt = False,
) -> None:
    """GUI를 실행한다."""
    from dbmeter.ui.qt.app import run_gui

    settings = _build_settings(weighting, response, device, offset_db, input_file, synthetic)
    raise typer.Exit(run_gui(settings))


@app.callback()
def _main(
    verbose: Annotated[bool, typer.Option("--verbose", "-v", help="디버그 로그")] = False,
) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
