"""세션 저장소 인터페이스."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol

from dbmeter.storage.models import SecondSummary, SessionMeta, SessionRecord, SessionStats


class SessionRepository(Protocol):
    def create_session(self, meta: SessionMeta) -> int: ...

    def add_summaries(self, session_id: int, rows: Sequence[SecondSummary]) -> None: ...

    def finish_session(self, session_id: int, ended_at: datetime, stats: SessionStats) -> None: ...

    def list_sessions(self) -> list[SessionRecord]: ...

    def get_session(self, session_id: int) -> SessionRecord | None: ...

    def get_summaries(self, session_id: int) -> list[SecondSummary]: ...

    def delete_session(self, session_id: int) -> None: ...

    def recover_unfinished(self, now: datetime) -> int: ...
