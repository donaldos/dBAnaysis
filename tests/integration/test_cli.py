"""CLI 스모크 테스트: 합성 신호원 측정(LN·알림 표시), 세션 상세의 LN."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from dbmeter.app.pipeline import create_services
from dbmeter.ui.cli import app

runner = CliRunner()


def test_cli_measure_with_alert_and_session_stats(isolated_user_dirs: Path) -> None:
    # 합성 분홍 잡음(약 65 dB) > 임계치 50 dB → 알림 1회 이상
    result = runner.invoke(
        app, ["cli", "--synthetic", "--duration", "2.5", "--alert-db", "50", "--alert-hold", "0"]
    )
    assert result.exit_code == 0, result.output
    assert "L10" in result.output
    assert "알림: 1회" in result.output

    sessions = create_services().repository.list_sessions()
    assert len(sessions) == 1
    shown = runner.invoke(app, ["sessions", "show", str(sessions[0].id)])
    assert shown.exit_code == 0, shown.output
    assert "L10" in shown.output
    assert "L90" in shown.output


def test_cli_impulse_response(isolated_user_dirs: Path) -> None:
    result = runner.invoke(
        app, ["cli", "--synthetic", "--duration", "1", "--response", "impulse", "--no-record"]
    )
    assert result.exit_code == 0, result.output
    assert "IMPULSE" in result.output
