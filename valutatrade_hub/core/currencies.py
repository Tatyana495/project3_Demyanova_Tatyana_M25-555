from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Dict

from .exceptions import CurrencyNotFoundError


@dataclass(frozen=True)
class Currency(ABC):
    code: str
    name: str

    def __post_init__(self) -> None:
        # Валидация name
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("name must be a non-empty string")

        # Нормализация и валидация code
        if not isinstance(self.code, str):
            raise ValueError("code must be a string")

        normalized = self.code.strip().upper()
        if not (2 <= len(normalized) <= 5):
            raise ValueError(
                "code length must be between 2 and 5 characters"
            )
        if " " in normalized:
            raise ValueError("code must not contain spaces")

        object.__setattr__(self, "code", normalized)
        object.__setattr__(self, "name", self.name.strip())

    @property
    def is_crypto(self) -> bool:
        return False

    @property
    def precision(self) -> int:
        # Для фиатных валют по умолчанию 2 знака
        return 2

    @abstractmethod
    def get_display_info(self) -> str:
        """Строковое представление для UI/логов."""
        ...


@dataclass(frozen=True)
class FiatCurrency(Currency):
    issuing_country: str

    def __post_init__(self) -> None:
        super().__post_init__()
        if (
            not isinstance(self.issuing_country, str)
            or not self.issuing_country.strip()
        ):
            raise ValueError(
                "issuing_country must be a non-empty string"
            )
        object.__setattr__(
            self,
            "issuing_country",
            self.issuing_country.strip(),
        )

    def get_display_info(self) -> str:
        return (
            f"[FIAT] {self.code} — {self.name} "
            f"(Issuing: {self.issuing_country})"
        )


@dataclass(frozen=True)
class CryptoCurrency(Currency):
    algorithm: str
    market_cap: float

    def __post_init__(self) -> None:
        super().__post_init__()
        if (
            not isinstance(self.algorithm, str)
            or not self.algorithm.strip()
        ):
            raise ValueError("algorithm must be a non-empty string")
        if (
            not isinstance(self.market_cap, (int, float))
            or self.market_cap < 0
        ):
            raise ValueError(
                "market_cap must be a non-negative number"
            )

        object.__setattr__(self, "algorithm", self.algorithm.strip())
        object.__setattr__(
            self,
            "market_cap",
            float(self.market_cap),
        )

    @property
    def is_crypto(self) -> bool:
        return True

    @property
    def precision(self) -> int:
        # Для криптовалют — 8 знаков после запятой
        return 8

    def get_display_info(self) -> str:
        return (
            f"[CRYPTO] {self.code} — {self.name} "
            f"(Algo: {self.algorithm}, MCAP: {self.market_cap:.2e})"
        )


# Реестр валют
_CURRENCY_REGISTRY: Dict[str, Currency] = {}


def register_currency(currency: Currency) -> None:
    """Регистрирует валюту в локальном реестре по её коду."""
    _CURRENCY_REGISTRY[currency.code] = currency


def get_currency(code: str) -> Currency:
    """Фабричный метод получения валюты по коду.

    :raises CurrencyNotFoundError: если валюта с таким кодом
    не зарегистрирована.
    """
    if not isinstance(code, str) or not code.strip():
        raise CurrencyNotFoundError(code=str(code))

    normalized = code.strip().upper()
    try:
        return _CURRENCY_REGISTRY[normalized]
    except KeyError:
        raise CurrencyNotFoundError(code=normalized)


# Алиасы для обратной совместимости
Fiat = FiatCurrency
Crypto = CryptoCurrency


def _init_default_registry() -> None:
    """Инициализирует базовый набор поддерживаемых валют."""
    defaults = [
        FiatCurrency(
            code="USD",
            name="US Dollar",
            issuing_country="United States",
        ),
        FiatCurrency(
            code="EUR",
            name="Euro",
            issuing_country="Eurozone",
        ),
        FiatCurrency(
            code="GBP",
            name="Pound Sterling",
            issuing_country="United Kingdom",
        ),
        FiatCurrency(
            code="RUB",
            name="Russian Ruble",
            issuing_country="Russia",
        ),
        CryptoCurrency(
            code="BTC",
            name="Bitcoin",
            algorithm="SHA-256",
            market_cap=1.12e12,
        ),
        CryptoCurrency(
            code="ETH",
            name="Ethereum",
            algorithm="Ethash",
            market_cap=4.8e11,
        ),
        CryptoCurrency(
            code="SOL",
            name="Solana",
            algorithm="Proof-of-History",
            market_cap=8.5e10,
        ),
    ]
    for cur in defaults:
        register_currency(cur)


# Инициализация реестра при импорте модуля
_init_default_registry()
