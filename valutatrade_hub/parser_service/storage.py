from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, Iterable, List

from valutatrade_hub.infra.settings import SettingsLoader

_settings = SettingsLoader()
_DATA_DIR = _settings.data_dir

EXCHANGE_RATES_PATH = _DATA_DIR / "exchange_rates.json"
RATES_CACHE_PATH = _DATA_DIR / "rates.json"


def _atomic_write(path: Path, payload: Any) -> None:
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    tmp_path.write_text(text, encoding="utf-8")
    os.replace(tmp_path, path)


def load_exchange_history() -> List[Dict[str, Any]]:
    """Загружает историю измерений из exchange_rates.json."""
    if not EXCHANGE_RATES_PATH.exists():
        return []
    try:
        text = EXCHANGE_RATES_PATH.read_text(encoding="utf-8")
    except OSError:
        return []
    if not text.strip():
        return []
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return []
    if isinstance(data, list):
        return data
    return []


def append_exchange_records(
    records: Iterable[Dict[str, Any]],
) -> None:
    """Добавляет записи в журнал exchange_rates.json атомарно."""
    existing = load_exchange_history()
    existing.extend(records)
    _atomic_write(EXCHANGE_RATES_PATH, existing)


def load_rates_cache() -> Dict[str, Any]:
    """Загружает кэш курсов из rates.json."""
    if not RATES_CACHE_PATH.exists():
        return {}
    try:
        text = RATES_CACHE_PATH.read_text(encoding="utf-8")
    except OSError:
        return {}
    if not text.strip():
        return {}
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return {}
    if isinstance(data, dict):
        return data
    return {}


def write_rates_cache(snapshot: Dict[str, Any]) -> None:
    """Перезаписывает локальный кэш rates.json атомарно."""
    _atomic_write(RATES_CACHE_PATH, snapshot)
