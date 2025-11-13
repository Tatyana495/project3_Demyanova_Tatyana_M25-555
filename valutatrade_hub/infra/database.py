from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Dict, List

from valutatrade_hub.infra.settings import SettingsLoader


class DatabaseManager:
    """Простая абстракция над JSON-файлами с блокировкой."""

    _instance: "DatabaseManager | None" = None
    _lock = threading.RLock()

    def __new__(cls, *a, **kw):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self) -> None:
        if getattr(self, "_init_done", False):
            return
        self._init_done = True
        s = SettingsLoader()
        self.users_path = s.data_dir / "users.json"
        self.portfolios_path = s.data_dir / "portfolios.json"
        self.rates_path = s.data_dir / "rates.json"
        self.session_path = s.data_dir / "session.json"

        for p, default in (
            (self.users_path, "[]"),
            (self.portfolios_path, "[]"),
            (self.rates_path, "{}"),
        ):
            if not p.exists():
                p.write_text(default, encoding="utf-8")

    # --- общие методы ---

    def load_json(self, path: Path) -> Any:
        with self._lock:
            return json.loads(path.read_text(encoding="utf-8"))

    def save_json(self, path: Path, obj: Any) -> None:
        with self._lock:
            path.write_text(
                json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8"
                )

    # --- сущности ---

    # users
    def users(self) -> List[Dict[str, Any]]:
        return list(self.load_json(self.users_path))

    def save_users(self, users: List[Dict[str, Any]]) -> None:
        self.save_json(self.users_path, users)

    # portfolios
    def portfolios(self) -> List[Dict[str, Any]]:
        return list(self.load_json(self.portfolios_path))

    def save_portfolios(self, items: List[Dict[str, Any]]) -> None:
        self.save_json(self.portfolios_path, items)

    # rates
    def rates(self) -> Dict[str, Any]:
        return dict(self.load_json(self.rates_path))

    def save_rates(self, rates: Dict[str, Any]) -> None:
        self.save_json(self.rates_path, rates)

    # session
    def session(self) -> Dict[str, Any]:
        try:
            return dict(self.load_json(self.session_path))
        except Exception:
            return {}

    def save_session(self, session: Dict[str, Any]) -> None:
        self.save_json(self.session_path, session)

    def clear_session(self) -> None:
        with self._lock:
            try:
                self.session_path.unlink()
            except FileNotFoundError:
                pass
