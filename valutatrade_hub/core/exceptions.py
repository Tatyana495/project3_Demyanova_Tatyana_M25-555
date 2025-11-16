from __future__ import annotations

from typing import Optional

__all__ = [
    "ValutaTradeError",
    "UserNotFoundError",
    "InsufficientFundsError",
    "CurrencyNotFoundError",
    "ApiRequestError",
]


__all__ = [
    "ValutaTradeError",
    "UserNotFoundError",
    "UsernameTakenError",
    "AuthError",
    "PortfolioNotFoundError",
    "WalletNotFoundError",
    "InsufficientFundsError",
    "CurrencyNotFoundError",
    "ApiRequestError",
    "UserNotFound",
    "UsernameTaken",
    "PortfolioNotFound",
    "WalletNotFound",
    "InsufficientFunds",
    "InvalidCurrencyCode",
    "RateUnavailable",
]


class ValutaTradeError(Exception):
    """Базовое исключение домена."""


class UserNotFoundError(ValutaTradeError):
    def __init__(self, username: Optional[str] = None) -> None:
        super().__init__(
            f"Пользователь '{username}' не найден"
            if username else "Пользователь не найден"
        )


class UsernameTakenError(ValutaTradeError):
    def __init__(self, username: str) -> None:
        super().__init__(f"Имя пользователя '{username}' уже занято")


class AuthError(ValutaTradeError):
    def __init__(self, message: str = "Неверный логин или пароль") -> None:
        super().__init__(message)


class PortfolioNotFoundError(ValutaTradeError):
    def __init__(self, user_id: Optional[int] = None) -> None:
        super().__init__(
            f"Портфель пользователя {user_id} не найден"
            if user_id is not None else "Портфель не найден"
        )


class WalletNotFoundError(ValutaTradeError):
    def __init__(self, code: str) -> None:
        super().__init__(f"Кошелёк '{code}' не найден")


class InsufficientFundsError(ValutaTradeError):
    """Недостаточно средств:
    доступно {available} {code}, требуется {required} {code}."""

    def __init__(self, available: float, required: float, code: str) -> None:
        super().__init__(
            f"Недостаточно средств: доступно {available:.4f} {code}, "
            f"требуется {required:.4f} {code}"
        )


class CurrencyNotFoundError(ValutaTradeError):
    """Неизвестная валюта '{code}'."""

    def __init__(self, code: str) -> None:
        super().__init__(f"Неизвестная валюта '{code}'")


class ApiRequestError(ValutaTradeError):
    """Ошибка при обращении к внешнему API: {reason}."""

    def __init__(self, reason: str = "неизвестная ошибка") -> None:
        super().__init__(f"Ошибка при обращении к внешнему API: {reason}")


# для обратной совместимости
UserNotFound = UserNotFoundError
UsernameTaken = UsernameTakenError
PortfolioNotFound = PortfolioNotFoundError
WalletNotFound = WalletNotFoundError
InsufficientFunds = InsufficientFundsError
InvalidCurrencyCode = CurrencyNotFoundError
RateUnavailable = ApiRequestError
