from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Dict, Final

# Соответствия тикера криптовалюты и ID в CoinGecko
CRYPTO_ID_MAP: Final[Dict[str, str]] = {
    "BTC": "bitcoin",
    "ETH": "ethereum",
    "SOL": "solana",
}

# Базовая фиатная валюта
DEFAULT_FIAT_BASE: Final[str] = "USD"

# Ключ ExchangeRate-API:
# по ТЗ можно вшить ключ в URL, но лучше позволить переопределять
EXCHANGE_RATE_API_KEY: Final[str] = os.getenv(
    "EXCHANGE_RATE_API_KEY",
    "3794687e7f627e3329fac74f",
)

# Эндпоинты
EXCHANGE_RATE_API_URL: Final[str] = (
    "https://v6.exchangerate-api.com/v6/"
    f"{EXCHANGE_RATE_API_KEY}/latest/{DEFAULT_FIAT_BASE}"
)

COINGECKO_API_URL: Final[str] = (
    "https://api.coingecko.com/api/v3/simple/price"
)

# В какой валюте CoinGecko отдаёт котировки
CRYPTO_VS_CURRENCY: Final[str] = "usd"


@dataclass(frozen=True)
class ParserSettings:
    """Параметры Parser Service (опциональный объект настроек)."""

    fiat_base: str = DEFAULT_FIAT_BASE
    rates_ttl_seconds: int = 300  # TTL на будущее, если понадобится
    timeout_seconds: int = 10
    # mutable default → через default_factory
    crypto_id_map: Dict[str, str] = field(
        default_factory=lambda: dict(CRYPTO_ID_MAP)
    )
