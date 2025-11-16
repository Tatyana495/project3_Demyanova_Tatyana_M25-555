from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List

from valutatrade_hub.core.exceptions import ApiRequestError

from .api_clients import (
    BaseApiClient,
    CoinGeckoClient,
    ExchangeRateApiClient,
)
from .config import CRYPTO_ID_MAP, DEFAULT_FIAT_BASE
from .storage import append_exchange_records, load_rates_cache, write_rates_cache

log = logging.getLogger("parser_service.updater")


def _now_utc_iso() -> str:
    """Текущее время в ISO-формате UTC с суффиксом 'Z'."""
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _parse_iso_utc(value: str | None) -> datetime | None:
    """Парсинг ISO-строки в datetime UTC, если возможно."""
    if not value:
        return None
    try:
        s = value
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        return datetime.fromisoformat(s).astimezone(timezone.utc)
    except Exception:  # noqa: BLE001
        return None


def _build_crypto_records(
    crypto_rates: Dict[str, float],
    ts_iso: str,
) -> List[Dict[str, Any]]:
    """Формирует записи журнала для криптовалют (BTC→USD и т.п.)."""
    records: List[Dict[str, Any]] = []
    for code, rate in crypto_rates.items():
        from_code = code.strip().upper()
        to_code = DEFAULT_FIAT_BASE
        rec_id = f"{from_code}_{to_code}_{ts_iso}"
        raw_id = CRYPTO_ID_MAP.get(from_code)
        record = {
            "id": rec_id,
            "from_currency": from_code,
            "to_currency": to_code,
            "rate": float(rate),
            "timestamp": ts_iso,
            "source": "CoinGecko",
            "meta": {
                "raw_id": raw_id,
            },
        }
        records.append(record)
    return records


def _build_fiat_records(
    fiat_rates: Dict[str, float],
    ts_iso: str,
) -> List[Dict[str, Any]]:
    """Формирует записи журнала для фиатных валют (EUR→USD и т.п.)."""
    records: List[Dict[str, Any]] = []
    for code, rate in fiat_rates.items():
        from_code = code.strip().upper()
        if from_code == DEFAULT_FIAT_BASE:
            continue
        to_code = DEFAULT_FIAT_BASE
        rec_id = f"{from_code}_{to_code}_{ts_iso}"
        record = {
            "id": rec_id,
            "from_currency": from_code,
            "to_currency": to_code,
            "rate": float(rate),
            "timestamp": ts_iso,
            "source": "ExchangeRate-API",
            "meta": {},
        }
        records.append(record)
    return records


def _merge_pairs_by_updated_at(
    existing_pairs: Dict[str, Dict[str, Any]],
    new_pairs: Dict[str, Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    """Сливает пары так, что более свежий updated_at побеждает."""
    merged: Dict[str, Dict[str, Any]] = dict(existing_pairs)

    for key, new_val in new_pairs.items():
        new_ts_raw = str(new_val.get("updated_at", ""))
        new_ts = _parse_iso_utc(new_ts_raw)

        old_val = merged.get(key)
        if old_val is None:
            merged[key] = new_val
            continue

        old_ts_raw = str(old_val.get("updated_at", ""))
        old_ts = _parse_iso_utc(old_ts_raw)

        if old_ts is None and new_ts is not None:
            merged[key] = new_val
            continue
        if old_ts is not None and new_ts is not None and new_ts > old_ts:
            merged[key] = new_val
            continue
        # иначе оставляем старое значение

    return merged


def _build_rates_snapshot(
    fiat_rates: Dict[str, float],
    fiat_ts: str | None,
    crypto_rates: Dict[str, float],
    crypto_ts: str | None,
    existing_pairs: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    """Готовит кэш для Core Service (rates.json) в формате из ТЗ.

    Формат:
        {
          "pairs": {
            "EUR_USD": {
              "rate": 0.927,
              "updated_at": "...",
              "source": "ExchangeRate-API"
            },
            "BTC_USD": {
              "rate": 59337.21,
              "updated_at": "...",
              "source": "CoinGecko"
            }
          },
          "last_refresh": "..."
        }
    """
    new_pairs: Dict[str, Dict[str, Any]] = {}

    # фиатные пары (EUR_USD, GBP_USD, RUB_USD, ...)
    if fiat_rates and fiat_ts:
        for code, rate in fiat_rates.items():
            from_code = code.strip().upper()
            if from_code == DEFAULT_FIAT_BASE:
                continue
            key = f"{from_code}_{DEFAULT_FIAT_BASE}"
            new_pairs[key] = {
                "rate": float(rate),
                "updated_at": fiat_ts,
                "source": "ExchangeRate-API",
            }

    # криптовалюты (BTC_USD, ETH_USD, ...)
    if crypto_rates and crypto_ts:
        for code, rate in crypto_rates.items():
            from_code = code.strip().upper()
            key = f"{from_code}_{DEFAULT_FIAT_BASE}"
            new_pairs[key] = {
                "rate": float(rate),
                "updated_at": crypto_ts,
                "source": "CoinGecko",
            }

    merged_pairs = _merge_pairs_by_updated_at(existing_pairs, new_pairs)

    snapshot: Dict[str, Any] = {
        "pairs": merged_pairs,
        "last_refresh": _now_utc_iso(),
    }
    return snapshot


class RatesStorage:
    """Адаптер поверх storage-модуля."""

    def load_cache(self) -> Dict[str, Any]:
        return load_rates_cache()

    def write_cache(self, snapshot: Dict[str, Any]) -> None:
        write_rates_cache(snapshot)

    def append_history(self, records: List[Dict[str, Any]]) -> None:
        append_exchange_records(records)


class RatesUpdater:
    """Точка входа логики парсинга и обновления курсов."""

    def __init__(
        self,
        fiat_client: BaseApiClient | None = None,
        crypto_client: BaseApiClient | None = None,
        storage: RatesStorage | None = None,
    ) -> None:
        self._fiat_client = fiat_client or ExchangeRateApiClient()
        self._crypto_client = crypto_client or CoinGeckoClient()
        self._storage = storage or RatesStorage()

    def run_update(self) -> Dict[str, Any]:
        """Запускает обновление курсов.

        1. Опрашивает все API-клиенты.
        2. Объединяет курсы.
        3. Обновляет журнал exchange_rates.json.
        4. Обновляет кэш rates.json.
        5. Логирует все шаги.

        Если оба клиента упали, бросает ApiRequestError.
        Если упал один — пишет в лог, но использует данные второго.
        """
        log.info("Starting rates update")

        fiat_rates: Dict[str, float] = {}
        fiat_ts: str | None = None
        crypto_rates: Dict[str, float] = {}
        crypto_ts: str | None = None

        # --- фиатные курсы ---
        try:
            fiat_rates, fiat_ts = self._fiat_client.fetch_rates()
            log.info(
                "Fiat rates fetched successfully: %d symbols",
                len(fiat_rates),
            )
        except ApiRequestError as exc:
            log.exception("Fiat client failed: %s", exc)

        # --- крипто курсы ---
        try:
            crypto_rates, crypto_ts = self._crypto_client.fetch_rates()
            log.info(
                "Crypto rates fetched successfully: %d symbols",
                len(crypto_rates),
            )
        except ApiRequestError as exc:
            log.exception("Crypto client failed: %s", exc)

        if not fiat_rates and not crypto_rates:
            msg = "Failed to fetch rates from all clients"
            log.error(msg)
            raise ApiRequestError(msg)

        # --- журнал exchange_rates.json ---
        records: List[Dict[str, Any]] = []
        if fiat_rates and fiat_ts:
            records.extend(_build_fiat_records(fiat_rates, fiat_ts))
        if crypto_rates and crypto_ts:
            records.extend(_build_crypto_records(crypto_rates, crypto_ts))

        if records:
            self._storage.append_history(records)
            log.info(
                "Appended %d records to exchange_rates.json",
                len(records),
            )
        else:
            log.warning("No records built for exchange_rates.json")

        # --- кэш rates.json ---
        existing = self._storage.load_cache()
        existing_pairs = existing.get("pairs") or {}
        if not isinstance(existing_pairs, dict):
            existing_pairs = {}

        snapshot = _build_rates_snapshot(
            fiat_rates=fiat_rates,
            fiat_ts=fiat_ts,
            crypto_rates=crypto_rates,
            crypto_ts=crypto_ts,
            existing_pairs=existing_pairs,
        )
        self._storage.write_cache(snapshot)
        log.info(
            "Updated rates cache (rates.json): %d pairs, last_refresh=%s",
            len(snapshot.get("pairs") or {}),
            snapshot.get("last_refresh"),
        )

        return {
            "fiat_count": len(fiat_rates),
            "crypto_count": len(crypto_rates),
            "records_written": len(records),
            "pairs_count": len(snapshot.get("pairs") or {}),
            "last_refresh": snapshot.get("last_refresh"),
        }


# Обёртка для совместимости со старым кодом
def update_rates_once() -> Dict[str, Any]:
    """Единоразовое обновление курсов (совместимость)."""
    updater = RatesUpdater()
    return updater.run_update()
