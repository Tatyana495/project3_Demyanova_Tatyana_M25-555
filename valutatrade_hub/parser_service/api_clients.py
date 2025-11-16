from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, Dict, Tuple

import requests

from valutatrade_hub.core.exceptions import ApiRequestError

from .config import (
    COINGECKO_API_URL,
    CRYPTO_ID_MAP,
    CRYPTO_VS_CURRENCY,
    EXCHANGE_RATE_API_URL,
)

log = logging.getLogger("parser_service.api")


def _now_utc_iso() -> str:
    """Текущее время в ISO-формате UTC с суффиксом 'Z'."""
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _parse_exchange_rate_timestamp(raw: Any) -> str:
    """Парсим время из ExchangeRate-API в ISO-UTC, если возможно."""
    if not isinstance(raw, str):
        return _now_utc_iso()
    try:
        # Пример: Fri, 10 Oct 2025 12:00:00 +0000
        dt = datetime.strptime(raw, "%a, %d %b %Y %H:%M:%S %z")
        dt_utc = dt.astimezone(timezone.utc)
        return dt_utc.replace(microsecond=0).isoformat().replace(
            "+00:00",
            "Z",
        )
    except Exception:  # noqa: BLE001
        return _now_utc_iso()


# === Базовый клиент ===


class BaseApiClient(ABC):
    """Абстрактный клиент внешнего API."""

    @abstractmethod
    def fetch_rates(self) -> Tuple[Dict[str, float], str]:
        """Вернуть (словарь курсов, timestamp в ISO-UTC)."""
        raise NotImplementedError


# === ExchangeRate-API (фиат) ===


class ExchangeRateApiClient(BaseApiClient):
    """Клиент для получения фиатных курсов из ExchangeRate-API."""

    def __init__(self, url: str = EXCHANGE_RATE_API_URL, timeout: int = 10):
        self.url = url
        self.timeout = timeout

    def fetch_rates(self) -> Tuple[Dict[str, float], str]:
        """Получение фиатных курсов.

        Возвращает:
            (rates, timestamp_iso)
        rates: EUR -> 0.927, GBP -> 0.809, ...
        """
        try:
            resp = requests.get(self.url, timeout=self.timeout)
        except requests.RequestException as exc:
            raise ApiRequestError(f"ExchangeRate-API network error: {exc}")
        try:
            resp.raise_for_status()
        except requests.RequestException as exc:
            raise ApiRequestError(f"ExchangeRate-API HTTP error: {exc}")

        try:
            data = resp.json()
        except ValueError as exc:
            raise ApiRequestError(
                f"ExchangeRate-API JSON parse error: {exc}"
            )

        if data.get("result") != "success":
            raise ApiRequestError(
                "ExchangeRate-API returned "
                f"result={data.get('result')!r}"
            )

        raw_ts = data.get("time_last_update_utc")
        ts_iso = _parse_exchange_rate_timestamp(raw_ts)

        # Пытаемся взять 'rates', а если его нет — 'conversion_rates'
        rates_raw = data.get("rates")
        if not isinstance(rates_raw, dict):
            rates_raw = data.get("conversion_rates") or {}
        if not isinstance(rates_raw, dict):
            raise ApiRequestError(
                "ExchangeRate-API response has no 'rates' or "
                "'conversion_rates' dict"
            )

        rates: Dict[str, float] = {}
        for code, value in rates_raw.items():
            try:
                rate = float(value)
            except (TypeError, ValueError):
                log.warning("Skip invalid fiat rate %r=%r", code, value)
                continue
            code_up = str(code).strip().upper()
            rates[code_up] = rate

        return rates, ts_iso


# === CoinGecko (крипта) ===


class CoinGeckoClient(BaseApiClient):
    """Клиент для получения крипто-курсов из CoinGecko."""

    def __init__(self, url: str = COINGECKO_API_URL, timeout: int = 10):
        self.url = url
        self.timeout = timeout
        self._ids = ",".join(CRYPTO_ID_MAP.values())

    def fetch_rates(self) -> Tuple[Dict[str, float], str]:
        """Получение крипто-курсов.

        Возвращает:
            (rates, timestamp_iso)
        rates: BTC -> 59337.21, ETH -> 3720.0, ...
        """
        params = {
            "ids": self._ids,
            "vs_currencies": CRYPTO_VS_CURRENCY,
        }
        try:
            resp = requests.get(self.url, params=params, timeout=self.timeout)
        except requests.RequestException as exc:
            raise ApiRequestError(f"CoinGecko network error: {exc}")
        try:
            resp.raise_for_status()
        except requests.RequestException as exc:
            raise ApiRequestError(f"CoinGecko HTTP error: {exc}")

        try:
            data = resp.json()
        except ValueError as exc:
            raise ApiRequestError(f"CoinGecko JSON parse error: {exc}")

        if not isinstance(data, dict):
            raise ApiRequestError("CoinGecko response is not a dict")

        ts_iso = _now_utc_iso()
        rates: Dict[str, float] = {}

        for code, cg_id in CRYPTO_ID_MAP.items():
            node = data.get(cg_id) or {}
            if not isinstance(node, dict):
                continue
            try:
                value = float(node.get(CRYPTO_VS_CURRENCY))
            except (TypeError, ValueError):
                log.warning("Skip invalid crypto rate %s (%s)", code, node)
                continue
            rates[code] = value

        return rates, ts_iso


# === Функции-обёртки для updater.py (обратная совместимость) ===


def fetch_fiat_rates() -> Tuple[Dict[str, float], str]:
    """Обёртка над ExchangeRateApiClient для существующего кода."""
    client = ExchangeRateApiClient()
    return client.fetch_rates()


def fetch_crypto_rates() -> Tuple[Dict[str, float], str]:
    """Обёртка над CoinGeckoClient для существующего кода."""
    client = CoinGeckoClient()
    return client.fetch_rates()
