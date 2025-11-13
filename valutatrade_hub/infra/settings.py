from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict


class SettingsLoader:
    _instance: "SettingsLoader | None" = None

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self, project_root: Path | None = None) -> None:
        if getattr(self, "_init_done", False):
            return
        self._init_done = True

        self.project_root = project_root or Path(__file__).resolve().parents[2]
        self.data_dir = Path(
            os.getenv("VALUTATRADE_DATA_DIR", self.project_root / "data")
            )
        self.logs_dir = Path(
            os.getenv("VALUTATRADE_LOG_DIR", self.project_root / "logs")
            )
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)

        # При желании — settings.json
        self.settings_path = self.project_root / "settings.json"
        self._settings: Dict[str, Any] = {}
        if self.settings_path.exists():
            try:
                self._settings = json.loads(
                    self.settings_path.read_text(encoding="utf-8")
                    )
            except Exception:
                self._settings = {}

    def get(self, key: str, default: Any = None) -> Any:
        return self._settings.get(key, default)
