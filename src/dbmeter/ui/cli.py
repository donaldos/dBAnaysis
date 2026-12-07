"""명령줄 인터페이스.

dbmeter devices | cli | gui
dbmeter calibrate auto | manual | show | reset | export | import
dbmeter sessions list | show | export | delete
"""

from __future__ import annotations

import logging
import math
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from dbmeter.app.alerts import AlertConfig, AlertEvent, LevelAlertMonitor
from dbmeter.app.config import MeterSettings
from dbmeter.app.services import AppServices, MeasurementSetup
from dbmeter.app.session import LatestReadingSink, MeasurementSession
from dbmeter.capture.devices import mic_permission_hint
from dbmeter.core.errors import DbMeterError
from dbmeter.core.types import LevelReading, Response, Weighting

app = typer.Typer(help="dbmeter — 데스크톱 소음 측정기", no_args_is_help=True)
calibrate_app = typer.Typer(help="마이크 보정", no_args_is_help=True)
sessions_app = typer.Typer(help="저장된 측정 세션", no_args_is_help=True)
app.add_typer(calibrate_app, name="calibrate")
app.add_typer(sessions_app, name="sessions")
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
    float | None,
    typer.Option("--offset-db", help="보정 오프셋(dB) 직접 지정. 보정 프로필보다 우선한다"),
]
FileOpt = Annotated[
    Path | None,
    typer.Option("--input-file", "-i", help="마이크 대신 오디오 파일 측정", exists=True),
]
SyntheticOpt = Annotated[
    bool, typer.Option("--synthetic", help="마이크 대신 합성 분홍 잡음(약 65 dB) 사용")
]
RecordOpt = Annotated[
    bool | None, typer.Option("--record/--no-record", help="세션 저장 여부 (기본: 설정값)")
]


def _services() -> AppServices:
    from dbmeter.app.pipeline import create_services

    return create_services()


def _build_settings(
    services: AppServices,
    weighting: Weighting | None = None,
    response: Response | None = None,
    device: str | None = None,
    input_file: Path | None = None,
    synthetic: bool = False,
    record: bool | None = None,
) -> MeterSettings:
    """명시된 옵션만 설정 파일·환경 변수·기본값 위에 덮어쓴다."""
    overrides: dict[str, Any] = {}
    if weighting is not None:
        overrides["weighting"] = weighting
    if response is not None:
        overrides["response"] = response
    if device is not None:
        overrides["device"] = int(device) if device.isdigit() else device
    if input_file is not None:
        overrides["source"] = "file"
        overrides["input_file"] = input_file
    elif synthetic:
        overrides["source"] = "synthetic"
    if record is not None:
        overrides["record_sessions"] = record
    return services.load_settings(**overrides)


def _prepare(
    services: AppServices, settings: MeterSettings, offset_db: float | None
) -> MeasurementSetup:
    try:
        setup = services.prepare(settings)
    except DbMeterError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    if offset_db is not None:
        setup = MeasurementSetup(
            settings=setup.settings.model_copy(update={"offset_db": offset_db}),
            device_id=setup.device_id,
            device_name=setup.device_name,
            host_api=setup.host_api,
            profile=None,
            os_warning=setup.os_warning,
        )
    return setup


def _print_setup(services: AppServices, setup: MeasurementSetup) -> None:
    s = setup.settings
    if setup.is_device:
        where = f"({setup.host_api}, {s.sample_rate} Hz)"
        console.print(f"[dim]장치:[/dim] {setup.device_name} [dim]{where}[/dim]")
        if setup.profile is not None:
            when = setup.profile.created_at.astimezone().strftime("%Y-%m-%d %H:%M")
            console.print(f"[dim]보정:[/dim] offset {s.offset_db:.2f} dB [dim]({when})[/dim]")
        else:
            console.print(
                f"[yellow]보정되지 않은 장치다 (기본 offset {s.offset_db:.1f} dB). "
                "정확한 값을 위해 `dbmeter calibrate auto` 또는 `manual`을 실행하라.[/yellow]"
            )
        if setup.os_warning:
            console.print(f"[yellow]⚠ {setup.os_warning}[/yellow]")
        if services.is_new_device(setup):
            console.print(
                "[yellow]이전에 사용한 장치와 다르다. 이 장치의 보정 상태를 확인하라.[/yellow]"
            )
    else:
        console.print(f"[dim]입력:[/dim] {setup.device_name}")


def _fmt(value: float) -> str:
    return "  --.-" if math.isnan(value) else f"{value:6.1f}"


class _AlertState:
    """CLI 임계치 알림. 판정은 처리 스레드에서, 표시·벨은 화면 루프에서 한다."""

    def __init__(self, threshold_db: float, hold_s: float) -> None:
        self._lock = threading.Lock()
        self._pending: list[AlertEvent] = []
        self.threshold_db = threshold_db
        self.active = False
        self.count = 0
        self.monitor = LevelAlertMonitor(AlertConfig(True, threshold_db, hold_s), self._on_event)

    def _on_event(self, event: AlertEvent) -> None:
        with self._lock:
            self._pending.append(event)

    def drain(self) -> bool:
        """새로 시작된 알림이 있으면 True (벨을 울린다)."""
        with self._lock:
            events, self._pending = self._pending, []
        started = False
        for e in events:
            self.active = e.active
            if e.active:
                self.count += 1
                started = True
        return started


def _render(
    reading: LevelReading | None,
    settings: MeterSettings,
    calibrated: bool,
    silent: bool = False,
    alert: _AlertState | None = None,
) -> Panel:
    title = "dbmeter" if calibrated else "dbmeter [yellow](미보정)[/yellow]"
    if reading is None:
        return Panel(Text("측정 대기 중…", style="dim"), title=title)
    warning = (
        Text(
            f"⚠ 마이크 입력이 완전히 무음(0)이다. 권한이 막혔을 수 있다: {mic_permission_hint()}",
            style="bold yellow",
        )
        if silent
        else Text("")
    )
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
    for _ in range(5):
        table.add_column(justify="right")
    table.add_row(*(Text(n, style="dim") for n in ("Leq", "Lmax", "Lmin", "Peak(Z)", "경과")))
    table.add_row(
        _fmt(reading.leq),
        _fmt(reading.lmax),
        _fmt(reading.lmin),
        _fmt(reading.peak),
        time.strftime("%H:%M:%S", time.gmtime(reading.elapsed_s)),
    )
    table.add_row(*(Text(n, style="dim") for n in ("L10", "L50", "L90", "", "")))
    table.add_row(_fmt(reading.l10), _fmt(reading.l50), _fmt(reading.l90), "", "")
    parts: list[Any] = [big, table, warning]
    if alert is not None:
        if alert.active:
            msg = f"⚠ 임계치 {alert.threshold_db:.1f} dB 초과"
            parts.append(Text(msg, style="bold white on red"))
        elif alert.count:
            parts.append(Text(f"알림 {alert.count}회 (임계치 {alert.threshold_db:.1f} dB)", "dim"))
    return Panel(Group(*parts), title=title, subtitle="Ctrl+C 로 종료")


def _run_live(
    services: AppServices,
    setup: MeasurementSetup,
    sinks: list[Any],
    duration_s: float | None,
    sink: LatestReadingSink,
    alert: _AlertState | None = None,
) -> MeasurementSession:
    silent = threading.Event()
    watch = services.input_check_sinks(setup, lambda s: silent.set() if s else silent.clear())
    extra = [alert.monitor] if alert is not None else []
    session = MeasurementSession()
    session.start(setup.settings, [sink, *watch, *extra, *sinks])
    period_s = 1.0 / setup.settings.ui_refresh_hz
    started = time.monotonic()

    def panel() -> Panel:
        return _render(sink.latest, setup.settings, setup.calibrated, silent.is_set(), alert)

    try:
        with Live(panel(), console=console, auto_refresh=False) as live:
            while session.running:
                if duration_s is not None and time.monotonic() - started >= duration_s:
                    break
                if alert is not None and alert.drain():
                    console.bell()
                live.update(panel(), refresh=True)
                time.sleep(period_s)
            live.update(panel(), refresh=True)
    except KeyboardInterrupt:
        pass
    finally:
        session.stop()
    return session


# ------------------------------------------------------------------ 측정
@app.command()
def devices() -> None:
    """오디오 입력 장치 목록과 보정 상태를 표시한다."""
    from dbmeter.capture.sounddevice_source import list_input_devices

    try:
        devs = list_input_devices()
    except DbMeterError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    services = _services()
    rate = services.load_settings().sample_rate
    table = Table(
        "번호", "이름", "호스트 API", "채널", "기본 샘플레이트", "기본", f"보정({rate} Hz)"
    )
    for d in devs:
        profile = services.profiles.load(d.device_id, rate)
        table.add_row(
            str(d.index),
            d.name,
            d.host_api,
            str(d.max_input_channels),
            f"{d.default_sample_rate:.0f}",
            "✔" if d.is_default else "",
            f"{profile.offset_db:.1f} dB" if profile else "",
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
    record: RecordOpt = None,
    duration_s: Annotated[
        float | None, typer.Option("--duration", "-t", help="측정 시간(s). 생략 시 Ctrl+C까지")
    ] = None,
    alert_db: Annotated[
        float | None,
        typer.Option("--alert-db", help="순간 레벨이 이 값(dB)을 넘으면 경고 표시와 벨"),
    ] = None,
    alert_hold_s: Annotated[
        float, typer.Option("--alert-hold", help="알림 전 초과 유지 시간(s)", min=0.0)
    ] = 1.0,
) -> None:
    """터미널에서 실시간 측정한다. 세션은 기본적으로 저장된다."""
    services = _services()
    settings = _build_settings(services, weighting, response, device, input_file, synthetic, record)
    setup = _prepare(services, settings, offset_db)
    _print_setup(services, setup)
    if setup.is_device:
        services.remember_device(settings, setup)

    finished: list[int] = []
    sink = LatestReadingSink()
    alert = _AlertState(alert_db, alert_hold_s) if alert_db is not None else None
    session = _run_live(
        services, setup, services.recording_sinks(setup, finished.append), duration_s, sink, alert
    )
    if session.error is not None:
        console.print(f"[red]측정 오류: {session.error}[/red]")
        raise typer.Exit(1)
    if alert is not None:
        console.print(f"임계치 {alert.threshold_db:.1f} dB 알림: {alert.count}회")
    if finished:
        console.print(f"[dim]세션 저장: #{', #'.join(map(str, finished))}[/dim]")


@app.command()
def gui(
    weighting: WeightingOpt = None,
    response: ResponseOpt = None,
    device: DeviceOpt = None,
    input_file: FileOpt = None,
    synthetic: SyntheticOpt = False,
) -> None:
    """GUI를 실행한다."""
    from dbmeter.ui.qt.app import run_gui

    services = _services()
    settings = _build_settings(services, weighting, response, device, input_file, synthetic)
    raise typer.Exit(run_gui(services, settings))


# ------------------------------------------------------------------ 보정
def _device_setup(device: str | None) -> tuple[AppServices, MeasurementSetup]:
    services = _services()
    setup = _prepare(services, _build_settings(services, device=device), None)
    if not setup.is_device:
        console.print("[red]마이크 입력 장치만 보정할 수 있다[/red]")
        raise typer.Exit(1)
    return services, setup


@calibrate_app.command("auto")
def calibrate_auto(
    reference_db: Annotated[
        float, typer.Option("--reference", help="교정기 출력 레벨 (dB SPL)")
    ] = 94.0,
    duration_s: Annotated[float, typer.Option("--duration", "-t", help="측정 시간(s)")] = 5.0,
    description: Annotated[str, typer.Option("--description", help="교정기 모델명 등")] = "",
    device: DeviceOpt = None,
    yes: Annotated[bool, typer.Option("--yes", "-y", help="확인 없이 저장")] = False,
) -> None:
    """음향 교정기(1 kHz)로 자동 보정한다."""
    from dbmeter.app.calibration_run import CalibrationRun
    from dbmeter.calibration.profile import CalibrationReference, ReferenceKind

    services, setup = _device_setup(device)
    _print_setup(services, setup)
    console.print(
        f"교정기를 마이크에 장착하고 {reference_db:.0f} dB(1 kHz)를 켠 뒤 Enter를 누르라.", end=""
    )
    if not yes:
        input()
    run = CalibrationRun()
    cal = run.start(setup, reference_db, duration_s)
    try:
        with console.status("측정 중…") as status:
            while run.running:
                status.update(f"측정 중… {cal.progress * 100:3.0f}%")
                time.sleep(0.1)
    except KeyboardInterrupt:
        run.cancel()
    result = run.wait(5)
    if result is None or not result.succeeded:
        console.print(f"[red]보정 실패: {result.message if result else '알 수 없음'}[/red]")
        raise typer.Exit(1)
    console.print(
        f"측정 {result.measured_db:.2f} dB, 표준편차 {result.stddev_db:.2f} dB → "
        f"보정량 {result.correction_db:+.2f} dB, 새 offset {result.new_offset_db:.2f} dB"
    )
    if not yes and not typer.confirm("저장할까?", default=True):
        raise typer.Exit(0)
    ref = CalibrationReference(
        kind=ReferenceKind.CALIBRATOR, level_db=reference_db, description=description
    )
    services.save_calibration(setup, result.new_offset_db, ref)
    console.print("[green]보정 프로필을 저장했다[/green]")


@calibrate_app.command("manual")
def calibrate_manual(
    reference_db: Annotated[
        float, typer.Option("--reference", help="같은 시간 동안 기준 계측기가 표시한 Leq (dB)")
    ],
    measured_db: Annotated[
        float | None,
        typer.Option("--measured", help="이 프로그램의 측정값(dB). 생략하면 --duration 동안 측정"),
    ] = None,
    duration_s: Annotated[float, typer.Option("--duration", "-t", help="측정 시간(s)")] = 10.0,
    description: Annotated[str, typer.Option("--description", help="기준 계측기 모델명 등")] = "",
    weighting: WeightingOpt = None,
    device: DeviceOpt = None,
) -> None:
    """기준 계측기 값으로 수동 보정한다. 두 계측기의 가중치(A/C/Z)를 같게 맞춘다."""
    from dbmeter.calibration.calibrator import CalibrationError, compute_offset
    from dbmeter.calibration.profile import CalibrationReference, ReferenceKind

    services, setup = _device_setup(device)
    if weighting is not None:
        setup = MeasurementSetup(
            setup.settings.model_copy(update={"weighting": weighting}),
            setup.device_id,
            setup.device_name,
            setup.host_api,
            setup.profile,
            setup.os_warning,
        )
    _print_setup(services, setup)
    if measured_db is None:
        console.print(
            f"{duration_s:.0f}초 동안 측정한다. 기준 계측기도 같은 시간 동안 Leq를 측정하라."
        )
        sink = LatestReadingSink()
        session = _run_live(services, setup, [], duration_s, sink)
        if session.error is not None or sink.latest is None:
            console.print(f"[red]측정 실패: {session.error}[/red]")
            raise typer.Exit(1)
        measured_db = sink.latest.leq
    try:
        new_offset = compute_offset(setup.settings.offset_db, measured_db, reference_db)
    except CalibrationError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    ref = CalibrationReference(
        kind=ReferenceKind.REFERENCE_METER, level_db=reference_db, description=description
    )
    services.save_calibration(setup, new_offset, ref)
    console.print(
        f"[green]측정 {measured_db:.2f} dB, 기준 {reference_db:.2f} dB → "
        f"새 offset {new_offset:.2f} dB 저장[/green]"
    )


@calibrate_app.command("show")
def calibrate_show() -> None:
    """저장된 보정 프로필 목록."""
    services = _services()
    profiles = services.profiles.list()
    if not profiles:
        console.print("저장된 보정 프로필이 없다")
        return
    table = Table("장치", "샘플레이트", "offset", "기준", "보정 일시")
    for p in profiles:
        table.add_row(
            p.device_id,
            str(p.sample_rate),
            f"{p.offset_db:.2f} dB",
            f"{p.reference.kind.value} {p.reference.level_db:.1f} dB {p.reference.description}",
            p.created_at.astimezone().strftime("%Y-%m-%d %H:%M"),
        )
    console.print(table)


@calibrate_app.command("reset")
def calibrate_reset(device: DeviceOpt = None) -> None:
    """현재 장치의 보정 프로필을 삭제한다."""
    services, setup = _device_setup(device)
    removed = services.reset_calibration(setup)
    console.print("보정 프로필을 삭제했다" if removed else "삭제할 보정 프로필이 없다")


@calibrate_app.command("export")
def calibrate_export(path: Path, device: DeviceOpt = None) -> None:
    """현재 장치의 보정 프로필을 파일로 내보낸다."""
    from dbmeter.calibration.profile import write_profile

    _, setup = _device_setup(device)
    if setup.profile is None:
        console.print("[red]현재 장치에 보정 프로필이 없다[/red]")
        raise typer.Exit(1)
    write_profile(setup.profile, path)
    console.print(f"내보냄: {path}")


@calibrate_app.command("import")
def calibrate_import(
    path: Annotated[Path, typer.Argument(exists=True)], device: DeviceOpt = None
) -> None:
    """보정 프로필 파일을 현재 장치에 적용한다."""
    from pydantic import ValidationError

    from dbmeter.calibration.profile import read_profile

    services, setup = _device_setup(device)
    try:
        profile = read_profile(path)
    except (ValidationError, ValueError) as exc:
        console.print(f"[red]프로필 파일이 올바르지 않다: {exc}[/red]")
        raise typer.Exit(1) from exc
    adopted = services.import_calibration(setup, profile)
    console.print(f"적용: offset {adopted.offset_db:.2f} dB → {setup.device_name}")


# ------------------------------------------------------------------ 세션
def _local(dt: datetime | None) -> str:
    return "" if dt is None else dt.astimezone().strftime("%Y-%m-%d %H:%M:%S")


@sessions_app.command("list")
def sessions_list(
    limit: Annotated[int, typer.Option("--limit", "-n", help="표시할 개수")] = 20,
) -> None:
    """저장된 세션 목록 (최신순)."""
    services = _services()
    table = Table("ID", "시작", "길이", "가중", "Leq", "Lmax", "장치", "보정")
    for r in services.repository.list_sessions()[:limit]:
        st = r.stats
        table.add_row(
            str(r.id),
            _local(r.meta.started_at),
            time.strftime("%H:%M:%S", time.gmtime(st.duration_s)) if st else "기록 중",
            f"{r.meta.weighting.value}/{r.meta.response.value[0].upper()}",
            _fmt(st.leq) if st else "",
            _fmt(st.lmax) if st else "",
            r.meta.device_name,
            "✔" if r.meta.calibrated else "",
        )
    console.print(table)


@sessions_app.command("show")
def sessions_show(session_id: int) -> None:
    """세션 상세 (메타데이터·통계)."""
    services = _services()
    r = services.repository.get_session(session_id)
    if r is None:
        console.print(f"[red]세션 #{session_id} 없음[/red]")
        raise typer.Exit(1)
    m, st = r.meta, r.stats
    console.print(f"세션 #{r.id}  {_local(m.started_at)} ~ {_local(r.ended_at)}")
    console.print(f"장치 {m.device_name} ({m.device_id}), {m.sample_rate} Hz, {m.source}")
    console.print(
        f"가중 {m.weighting.value}, 응답 {m.response.value}, offset {m.offset_db:.2f} dB, "
        f"보정 {'예 (' + _local(m.calibrated_at) + ')' if m.calibrated else '아니오'}"
    )
    if st is not None:
        console.print(
            f"길이 {st.duration_s:.1f} s, Leq {_fmt(st.leq)}, Lmax {_fmt(st.lmax)}, "
            f"Lmin {_fmt(st.lmin)}, Peak {_fmt(st.peak)}"
        )
    from dbmeter.dsp.statistics import EXCEEDANCE_PERCENTS, percentile_level

    leq = [s.leq for s in services.repository.get_summaries(session_id)]
    if leq:
        ln = ", ".join(
            f"L{n} {_fmt(percentile_level(leq, n)).strip()}" for n in EXCEEDANCE_PERCENTS
        )
        console.print(f"통계 (1초 Leq {len(leq)}개): {ln}")


@sessions_app.command("export")
def sessions_export(
    session_id: int,
    path: Annotated[Path | None, typer.Argument(help="CSV 경로 (기본: 현재 폴더)")] = None,
) -> None:
    """세션의 1초 요약을 CSV로 내보낸다."""
    from dbmeter.storage.export import default_filename, export_csv

    services = _services()
    r = services.repository.get_session(session_id)
    if r is None:
        console.print(f"[red]세션 #{session_id} 없음[/red]")
        raise typer.Exit(1)
    out = path or Path(default_filename(r))
    export_csv(r, services.repository.get_summaries(session_id), out)
    console.print(f"내보냄: {out}")


@sessions_app.command("delete")
def sessions_delete(
    session_id: int,
    yes: Annotated[bool, typer.Option("--yes", "-y", help="확인 없이 삭제")] = False,
) -> None:
    """세션을 삭제한다."""
    services = _services()
    if services.repository.get_session(session_id) is None:
        console.print(f"[red]세션 #{session_id} 없음[/red]")
        raise typer.Exit(1)
    if not yes and not typer.confirm(f"세션 #{session_id}을(를) 삭제할까?"):
        raise typer.Exit(0)
    services.repository.delete_session(session_id)
    console.print(f"삭제: #{session_id}")


@app.callback()
def _main(
    verbose: Annotated[bool, typer.Option("--verbose", "-v", help="디버그 로그")] = False,
) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        from dbmeter.app.pipeline import create_services

        recovered = create_services().repository.recover_unfinished(datetime.now().astimezone())
        if recovered:
            logging.getLogger(__name__).info("비정상 종료된 세션 %d개를 마감함", recovered)
    except Exception:
        logging.getLogger(__name__).exception("세션 복구 실패")
