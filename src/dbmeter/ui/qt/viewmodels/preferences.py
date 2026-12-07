"""ViewModel이 화면 선택값을 저장하는 인터페이스 (구현: AppController)."""

from __future__ import annotations

from typing import Any, Protocol

from dbmeter.app.config import MeterSettings


class PreferenceStore(Protocol):
    @property
    def settings(self) -> MeterSettings: ...

    def set_preferences(self, **updates: Any) -> None: ...
