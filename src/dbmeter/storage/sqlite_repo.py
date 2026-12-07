"""SQLite 세션 저장소.

연결은 작업마다 새로 연다: 처리 스레드(기록)와 UI 스레드(조회)가 동시에 쓰므로
스레드 간 연결 공유를 피한다. WAL 모드로 읽기와 쓰기가 서로 막지 않게 한다.
NaN은 NULL로 저장한다.
"""

from __future__ import annotations

import math
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from dbmeter.core.types import Response, Weighting
from dbmeter.storage.models import SecondSummary, SessionMeta, SessionRecord, SessionStats

SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at    TEXT NOT NULL,
    ended_at      TEXT,
    device_id     TEXT NOT NULL,
    device_name   TEXT NOT NULL,
    sample_rate   INTEGER NOT NULL,
    weighting     TEXT NOT NULL,
    response      TEXT NOT NULL,
    offset_db     REAL NOT NULL,
    calibrated    INTEGER NOT NULL,
    calibrated_at TEXT,
    source        TEXT NOT NULL,
    note          TEXT NOT NULL DEFAULT '',
    duration_s    REAL,
    leq           REAL,
    lmax          REAL,
    lmin          REAL,
    peak          REAL
);
CREATE TABLE IF NOT EXISTS summaries (
    session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    second     INTEGER NOT NULL,
    leq        REAL,
    lmax       REAL,
    lmin       REAL,
    peak       REAL,
    PRIMARY KEY (session_id, second)
) WITHOUT ROWID;
"""


def _num(v: float) -> float | None:
    return None if math.isnan(v) else v


def _val(v: float | None) -> float:
    return math.nan if v is None else float(v)


def _dt(s: str | None) -> datetime | None:
    return None if s is None else datetime.fromisoformat(s)


class SqliteSessionRepository:
    def __init__(self, path: Path) -> None:
        self._path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(_SCHEMA)
            conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")

    @property
    def path(self) -> Path:
        return self._path

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self._path, timeout=5.0)
        try:
            conn.execute("PRAGMA foreign_keys=ON")
            with conn:  # 트랜잭션: 성공 시 커밋, 예외 시 롤백
                yield conn
        finally:
            conn.close()

    # ------------------------------------------------------------ 쓰기
    def create_session(self, meta: SessionMeta) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                """INSERT INTO sessions (started_at, device_id, device_name, sample_rate,
                       weighting, response, offset_db, calibrated, calibrated_at, source, note)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    meta.started_at.isoformat(),
                    meta.device_id,
                    meta.device_name,
                    meta.sample_rate,
                    meta.weighting.value,
                    meta.response.value,
                    meta.offset_db,
                    int(meta.calibrated),
                    meta.calibrated_at.isoformat() if meta.calibrated_at else None,
                    meta.source,
                    meta.note,
                ),
            )
            assert cur.lastrowid is not None
            return int(cur.lastrowid)

    def add_summaries(self, session_id: int, rows: Sequence[SecondSummary]) -> None:
        if not rows:
            return
        with self._connect() as conn:
            conn.executemany(
                """INSERT OR REPLACE INTO summaries (session_id, second, leq, lmax, lmin, peak)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                [
                    (session_id, r.second, _num(r.leq), _num(r.lmax), _num(r.lmin), _num(r.peak))
                    for r in rows
                ],
            )

    def finish_session(self, session_id: int, ended_at: datetime, stats: SessionStats) -> None:
        with self._connect() as conn:
            conn.execute(
                """UPDATE sessions SET ended_at=?, duration_s=?, leq=?, lmax=?, lmin=?, peak=?
                   WHERE id=?""",
                (
                    ended_at.isoformat(),
                    stats.duration_s,
                    _num(stats.leq),
                    _num(stats.lmax),
                    _num(stats.lmin),
                    _num(stats.peak),
                    session_id,
                ),
            )

    def delete_session(self, session_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM sessions WHERE id=?", (session_id,))

    def update_note(self, session_id: int, note: str) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE sessions SET note=? WHERE id=?", (note, session_id))

    def recover_unfinished(self, now: datetime) -> int:
        """비정상 종료로 ended_at이 없는 세션을 1초 요약으로 마감한다. 마감한 개수를 반환."""
        recovered = 0
        with self._connect() as conn:
            ids = [r[0] for r in conn.execute("SELECT id FROM sessions WHERE ended_at IS NULL")]
        for sid in ids:
            rows = self.get_summaries(sid)
            if rows:
                energy = [10.0 ** (r.leq / 10.0) for r in rows if not math.isnan(r.leq)]
                mins = [r.lmin for r in rows if not math.isnan(r.lmin)]
                stats = SessionStats(
                    duration_s=float(rows[-1].second + 1),
                    leq=10.0 * math.log10(sum(energy) / len(energy)) if energy else math.nan,
                    lmax=max(r.lmax for r in rows),
                    lmin=min(mins) if mins else math.nan,
                    peak=max(r.peak for r in rows),
                )
            else:
                stats = SessionStats(0.0, math.nan, math.nan, math.nan, math.nan)
            self.finish_session(sid, now, stats)
            recovered += 1
        return recovered

    # ------------------------------------------------------------ 읽기
    def list_sessions(self) -> list[SessionRecord]:
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("SELECT * FROM sessions ORDER BY started_at DESC, id DESC")
            return [self._record(r) for r in rows]

    def get_session(self, session_id: int) -> SessionRecord | None:
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
            return None if row is None else self._record(row)

    def get_summaries(self, session_id: int) -> list[SecondSummary]:
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT second, leq, lmax, lmin, peak FROM summaries
                   WHERE session_id=? ORDER BY second""",
                (session_id,),
            )
            return [
                SecondSummary(int(s), _val(leq), _val(lmax), _val(lmin), _val(peak))
                for s, leq, lmax, lmin, peak in rows
            ]

    @staticmethod
    def _record(r: sqlite3.Row) -> SessionRecord:
        started = datetime.fromisoformat(r["started_at"])
        meta = SessionMeta(
            started_at=started,
            device_id=r["device_id"],
            device_name=r["device_name"],
            sample_rate=int(r["sample_rate"]),
            weighting=Weighting(r["weighting"]),
            response=Response(r["response"]),
            offset_db=float(r["offset_db"]),
            calibrated=bool(r["calibrated"]),
            calibrated_at=_dt(r["calibrated_at"]),
            source=r["source"],
            note=r["note"],
        )
        stats = None
        if r["duration_s"] is not None:
            stats = SessionStats(
                duration_s=float(r["duration_s"]),
                leq=_val(r["leq"]),
                lmax=_val(r["lmax"]),
                lmin=_val(r["lmin"]),
                peak=_val(r["peak"]),
            )
        return SessionRecord(int(r["id"]), meta, _dt(r["ended_at"]), stats)
