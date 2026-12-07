"""사용자 설정·데이터 경로 (platformdirs).

DBMETER_HOME 환경 변수를 지정하면 그 아래 config/, data/를 쓴다 (테스트·휴대용 실행).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from platformdirs import user_config_path, user_data_path

APP_NAME = "dbmeter"
HOME_ENV = "DBMETER_HOME"


@dataclass(frozen=True, slots=True)
class AppPaths:
    config_dir: Path
    data_dir: Path

    @property
    def settings_file(self) -> Path:
        return self.config_dir / "settings.json"

    @property
    def profiles_dir(self) -> Path:
        return self.data_dir / "profiles"

    @property
    def sessions_db(self) -> Path:
        return self.data_dir / "sessions.db"


def default_paths() -> AppPaths:
    home = os.environ.get(HOME_ENV)
    if home:
        root = Path(home)
        return AppPaths(config_dir=root / "config", data_dir=root / "data")
    return AppPaths(
        config_dir=user_config_path(APP_NAME, appauthor=False),
        data_dir=user_data_path(APP_NAME, appauthor=False),
    )
