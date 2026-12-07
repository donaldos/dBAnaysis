"""세션 저장소·1초 요약 기록·CSV 내보내기."""

from __future__ import annotations

import csv
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from dbmeter.capture.synthetic_source import SyntheticSource, sine, tone_burst
from dbmeter.core.types import LevelReading, Response, Weighting
from dbmeter.dsp.metrics import LevelMeter
from dbmeter.storage.export import column_names, default_filename, export_csv
from dbmeter.storage.models import SecondSummary, SessionMeta, SessionStats
from dbmeter.storage.recorder import SessionRecorder
from dbmeter.storage.sqlite_repo import SqliteSessionRepository
from tests.conftest import TEST_OFFSET_DB

T0 = datetime(2026, 12, 7, 5, 0, 0, tzinfo=UTC)


def _meta(**kw: object) -> SessionMeta:
    base: dict[str, object] = {
        "started_at": T0,
        "device_id": "MME:마이크",
        "device_name": "마이크",
        "sample_rate": 48_000,
        "weighting": Weighting.A,
        "response": Response.FAST,
        "offset_db": 120.0,
        "calibrated": False,
    }
    base.update(kw)
    return SessionMeta(**base)  # type: ignore[arg-type]


@pytest.fixture
def repo(tmp_path: Path) -> SqliteSessionRepository:
    return SqliteSessionRepository(tmp_path / "sessions.db")


class FakeClock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now


def _record(
    repo: SqliteSessionRepository,
    signal: np.ndarray,
    weighting: Weighting = Weighting.Z,
    block_size: int = 1024,
) -> SessionRecorder:
    fs = 48_000
    clock = FakeClock()
    rec = SessionRecorder(repo, _meta(), clock=clock)
    meter = LevelMeter(weighting, Response.FAST, fs, offset_db=TEST_OFFSET_DB)
    for block in SyntheticSource(signal, fs, block_size).blocks():
        for r in meter.process(block):
            clock.now = T0 + timedelta(seconds=r.elapsed_s)
            rec.on_reading(r)
    rec.close()
    return rec


# ------------------------------------------------------------------ 저장소
def test_repository_roundtrip(repo: SqliteSessionRepository) -> None:
    meta = _meta(calibrated=True, calibrated_at=T0 - timedelta(days=1), note="테스트")
    sid = repo.create_session(meta)
    rows = [SecondSummary(0, 60.0, 62.0, math.nan, 75.0), SecondSummary(1, 61.0, 63.0, 59.0, 76.0)]
    repo.add_summaries(sid, rows)
    rec = repo.get_session(sid)
    assert rec is not None
    assert rec.meta == meta
    assert rec.ended_at is None
    assert rec.stats is None
    got = repo.get_summaries(sid)
    assert got[1] == rows[1]
    assert math.isnan(got[0].lmin)  # NaN ↔ NULL

    stats = SessionStats(2.0, 60.5, 63.0, 59.0, 76.0)
    repo.finish_session(sid, T0 + timedelta(seconds=2), stats)
    rec = repo.get_session(sid)
    assert rec is not None
    assert rec.stats == stats
    assert rec.ended_at == T0 + timedelta(seconds=2)


def test_list_newest_first_and_delete_cascades(repo: SqliteSessionRepository) -> None:
    a = repo.create_session(_meta(started_at=T0))
    b = repo.create_session(_meta(started_at=T0 + timedelta(hours=1)))
    repo.add_summaries(a, [SecondSummary(0, 1, 1, 1, 1)])
    assert [r.id for r in repo.list_sessions()] == [b, a]
    repo.delete_session(a)
    assert repo.get_session(a) is None
    assert repo.get_summaries(a) == []
    assert [r.id for r in repo.list_sessions()] == [b]


def test_recover_unfinished(repo: SqliteSessionRepository) -> None:
    sid = repo.create_session(_meta())
    repo.add_summaries(
        sid, [SecondSummary(0, 60.0, 61, 59, 70), SecondSummary(1, 70.0, 72, 68, 80)]
    )
    assert repo.recover_unfinished(T0 + timedelta(hours=1)) == 1
    rec = repo.get_session(sid)
    assert rec is not None
    assert rec.stats is not None
    assert rec.stats.duration_s == 2.0
    assert rec.stats.leq == pytest.approx(10 * math.log10((1e6 + 1e7) / 2))
    assert rec.stats.lmax == 72
    assert repo.recover_unfinished(T0) == 0


# ------------------------------------------------------------------ 기록 Sink
def test_recorder_one_second_summaries(repo: SqliteSessionRepository) -> None:
    """60 dB 1초 + 80 dB 1초 + 60 dB 1초 → 1초 Leq가 각 구간 레벨과 일치."""
    fs = 48_000
    lv = [60.0, 80.0, 60.0]
    x = np.concatenate([sine(1000.0, v - TEST_OFFSET_DB, 1.0, fs) for v in lv])
    rec = _record(repo, x)
    assert len(rec.session_ids) == 1
    rows = repo.get_summaries(rec.session_ids[0])
    assert [r.second for r in rows] == [0, 1, 2]
    for row, level in zip(rows, lv, strict=True):
        assert row.leq == pytest.approx(level, abs=0.05)
        assert row.peak == pytest.approx(level + 3.01, abs=0.05)
    # Fast 응답: 80→60 dB 감쇠 중인 3초째 Lmax는 이전 구간의 영향으로 60보다 크다
    assert rows[1].lmax == pytest.approx(80.0, abs=0.1)
    assert rows[2].lmax > 60.5
    assert rows[2].lmin == pytest.approx(60.0, abs=0.2)

    record = repo.get_session(rec.session_ids[0])
    assert record is not None
    assert record.stats is not None
    assert record.stats.duration_s == pytest.approx(3.0)
    expected_leq = 10 * math.log10(np.mean([10 ** (v / 10) for v in lv]))
    assert record.stats.leq == pytest.approx(expected_leq, abs=0.05)
    assert record.meta.weighting is Weighting.Z
    assert record.meta.started_at == T0


def test_recorder_summaries_consistent_with_total_leq(repo: SqliteSessionRepository) -> None:
    """1초 Leq들의 에너지 평균 = 세션 Leq (블록 크기와 무관)."""
    fs = 48_000
    x = tone_burst(1000.0, -40.0, on_s=1.3, off_s=2.2, sample_rate=fs, lead_s=0.7)
    for block_size in (512, 4096):
        rec = _record(repo, x, Weighting.A, block_size)
        rows = repo.get_summaries(rec.session_ids[0])
        record = repo.get_session(rec.session_ids[0])
        assert record is not None
        assert record.stats is not None
        # 신호 4.2 s → 마지막 행은 0.2 s짜리 부분 구간: 구간 길이로 가중
        spans = [1.0] * (len(rows) - 1) + [record.stats.duration_s - (len(rows) - 1)]
        assert spans[-1] == pytest.approx(0.2)
        energy = sum(10 ** (r.leq / 10) * s for r, s in zip(rows, spans, strict=True))
        total_leq = 10 * math.log10(energy / sum(spans))
        assert total_leq == pytest.approx(record.stats.leq, abs=0.01)
        # 무음 구간도 NaN이 아니라 바닥값으로 기록된다
        assert all(not math.isnan(r.leq) for r in rows)


def test_recorder_partial_last_second(repo: SqliteSessionRepository) -> None:
    x = sine(1000.0, 70.0 - TEST_OFFSET_DB, 2.5, 48_000)
    rec = _record(repo, x)
    rows = repo.get_summaries(rec.session_ids[0])
    assert [r.second for r in rows] == [0, 1, 2]
    assert rows[2].leq == pytest.approx(70.0, abs=0.05)


def _reading(elapsed: float, w: Weighting = Weighting.A) -> LevelReading:
    return LevelReading(
        elapsed, 60.0, 60.0, 60.0, 60.0, 70.0, w, Response.FAST, elapsed, 60.0, 60.0, 60.0, 70.0
    )


def test_recorder_splits_on_reconfigure_and_reset(repo: SqliteSessionRepository) -> None:
    finished: list[int] = []
    rec = SessionRecorder(repo, _meta(), clock=FakeClock(), on_session_finished=finished.append)
    for i in range(1, 21):
        rec.on_reading(_reading(i * 0.1))
    for i in range(1, 11):  # 가중치 변경
        rec.on_reading(_reading(i * 0.1, Weighting.C))
    for i in range(1, 6):  # 리셋 (경과 시간 감소)
        rec.on_reading(_reading(i * 0.1, Weighting.C))
    rec.close()
    assert len(rec.session_ids) == 3
    assert finished == rec.session_ids
    sessions = {r.id: r for r in repo.list_sessions()}
    assert sessions[rec.session_ids[0]].meta.weighting is Weighting.A
    assert sessions[rec.session_ids[1]].meta.weighting is Weighting.C
    assert all(sessions[s].ended_at is not None for s in rec.session_ids)


def test_recorder_survives_repository_failure(repo: SqliteSessionRepository) -> None:
    class Broken:
        def create_session(self, meta: SessionMeta) -> int:
            raise OSError("disk full")

    rec = SessionRecorder(Broken(), _meta())  # type: ignore[arg-type]
    rec.on_reading(_reading(0.1))  # 예외가 측정으로 전파되지 않는다
    rec.on_reading(_reading(0.2))
    rec.close()


def test_close_without_readings_is_noop(repo: SqliteSessionRepository) -> None:
    rec = SessionRecorder(repo, _meta())
    rec.close()
    assert repo.list_sessions() == []


# ------------------------------------------------------------------ CSV
def test_export_csv(repo: SqliteSessionRepository, tmp_path: Path) -> None:
    sid = repo.create_session(_meta(weighting=Weighting.A, response=Response.SLOW))
    rows = [SecondSummary(0, 60.0, 62.0, math.nan, 75.0), SecondSummary(1, 61.0, 63.0, 59.0, 76.0)]
    repo.add_summaries(sid, rows)
    record = repo.get_session(sid)
    assert record is not None
    path = tmp_path / default_filename(record)
    export_csv(record, repo.get_summaries(sid), path)
    with path.open(encoding="utf-8", newline="") as f:
        data = list(csv.reader(f))
    assert data[0] == column_names(record)
    assert data[0][2:] == ["LAeq_dB", "LASmax_dB", "LASmin_dB", "LZpeak_dB"]
    assert data[1][0] == "1"
    assert data[1][4] == ""  # NaN → 빈 칸
    assert data[2][2:] == ["61.00", "63.00", "59.00", "76.00"]
    assert datetime.fromisoformat(data[1][1]) == T0 + timedelta(seconds=1)
    assert path.name.startswith("dbmeter_")
    assert path.name.endswith("_A.csv")
