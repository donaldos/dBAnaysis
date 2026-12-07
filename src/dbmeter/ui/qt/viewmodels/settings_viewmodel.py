"""설정 화면 ViewModel. 편집 중인 값(draft)을 들고 있다가 저장할 때 검증·적용한다."""

from __future__ import annotations

from typing import Any, Protocol

from pydantic import ValidationError
from PySide6.QtCore import QObject, Signal

from dbmeter.app.config import MeterSettings
from dbmeter.capture.devices import InputDeviceInfo
from dbmeter.ui.i18n import tr

EDITABLE_FIELDS: tuple[str, ...] = (
    "device",
    "sample_rate",
    "wasapi_exclusive",
    "record_sessions",
    "theme",
    "language",
    "display_floor_db",
    "ui_refresh_hz",
    "zone_warn_db",
    "zone_danger_db",
)


class SettingsController(Protocol):
    @property
    def settings(self) -> MeterSettings: ...

    def list_devices(self) -> list[InputDeviceInfo]: ...

    def apply_settings(self, new: MeterSettings) -> None: ...


class SettingsViewModel(QObject):
    changed = Signal()
    message = Signal(str)
    error = Signal(str)

    def __init__(
        self, controller: SettingsController, data_dir: str = "", parent: QObject | None = None
    ) -> None:
        super().__init__(parent)
        self._controller = controller
        self.data_dir = data_dir
        self._draft: dict[str, Any] = {}
        self._devices: list[tuple[str, str | None]] = []
        self.revert()

    # ------------------------------------------------------------ 표시 속성
    def value(self, field: str) -> Any:
        return self._draft[field]

    @property
    def dirty(self) -> bool:
        current = self._controller.settings
        return any(self._draft[f] != getattr(current, f) for f in EDITABLE_FIELDS)

    @property
    def devices(self) -> list[tuple[str, str | int | None]]:
        """(표시 이름, 설정값). 현재 설정값이 목록에 없으면(번호·이름 일부) 맨 뒤에 덧붙인다."""
        items: list[tuple[str, str | int | None]] = [(tr("set.device.default"), None)]
        items += self._devices
        current = self._draft["device"]
        if current is not None and all(v != current for _, v in items):
            items.append((str(current), current))
        return items

    # ------------------------------------------------------------ 명령
    def refresh_devices(self) -> None:
        self._devices = [
            (f"{d.name} ({d.host_api})", d.selector) for d in self._controller.list_devices()
        ]
        self.changed.emit()

    def set_value(self, field: str, value: Any) -> None:
        if field not in EDITABLE_FIELDS:
            raise KeyError(field)
        self._draft[field] = value
        self.changed.emit()

    def revert(self) -> None:
        current = self._controller.settings
        self._draft = {f: getattr(current, f) for f in EDITABLE_FIELDS}
        self.changed.emit()

    def save(self) -> bool:
        old = self._controller.settings
        try:
            new = MeterSettings.model_validate({**old.model_dump(), **self._draft})
        except ValidationError as exc:
            msgs = "; ".join(e["msg"] for e in exc.errors())
            self.error.emit(tr("set.invalid", msg=msgs))
            return False
        self._controller.apply_settings(new)
        self.revert()
        self.message.emit(
            tr("set.restart_language") if new.language != old.language else tr("set.saved")
        )
        return True
