# вспомогательные функции
from __future__ import annotations

from typing import Optional

from valutatrade_hub.core.currencies import Crypto, Currency, Fiat
from valutatrade_hub.core.exceptions import InvalidCurrencyCode, RateUnavailable

# Базовый набор валют
DEFAULT_FIAT = {"USD", "EUR", "RUB"}
DEFAULT_CRYPTO = {"BTC", "ETH"}


def normalize_code(code: str) -> str:
    return (code or "").strip().upper()


def make_currency(code: str) -> Currency:
    c = normalize_code(code)
    if not c:
        raise InvalidCurrencyCode("Код валюты пуст")
    if c in DEFAULT_FIAT:
        return Fiat(c)
    if c in DEFAULT_CRYPTO:
        return Crypto(c)
    # Можно разрешить «неизвестные», но в задачах чаще строже:
    raise InvalidCurrencyCode(f"Неизвестный код валюты: {c}")


def convert(amount: float, rate: Optional[float]) -> float:
    if rate is None:
        raise RateUnavailable("Нет курса для конвертации")
    return amount * rate
