from __future__ import annotations

import hashlib
import secrets
from datetime import datetime
from typing import Any, Dict, Optional

from valutatrade_hub.core.exceptions import (
    InsufficientFundsError,
    WalletNotFoundError,
)

__all__ = ["User", "Wallet", "Portfolio"]


class User:
    """
    Пользователь системы.

    Приватные атрибуты:
        _user_id: int — идентификатор.
        _username: str — имя пользователя.
        _hashed_password: str — хэш пароля.
        _salt: str — соль.
        _registration_date: datetime — дата регистрации.
    """

    def __init__(
        self,
        user_id: int,
        username: str,
        password: str,
        salt: Optional[str] = None,
        registration_date: Optional[datetime] = None,
        *,
        prehashed: bool = False,
    ) -> None:
        if not isinstance(user_id, int) or user_id <= 0:
            raise ValueError("user_id должен быть положительным целым числом")
        self._user_id = user_id

        self.username = username  # через сеттер с валидацией

        if salt is None:
            salt = secrets.token_urlsafe(8)
        self._salt = salt

        if registration_date is None:
            registration_date = datetime.utcnow()
        if not isinstance(registration_date, datetime):
            raise TypeError("registration_date должен быть объектом datetime")
        self._registration_date = registration_date

        if not isinstance(password, str) or len(password) < 4:
            raise ValueError("password не менее 4 символов")

        if prehashed:
            self._hashed_password = password
        else:
            self._hashed_password = self._hash_password(password, self._salt)

    @staticmethod
    def _hash_password(password: str, salt: str) -> str:
        to_hash = (password + salt).encode("utf-8")
        return hashlib.sha256(to_hash).hexdigest()

    def get_user_info(self) -> Dict[str, Any]:
        return {
            "user_id": self._user_id,
            "username": self._username,
            "registration_date": self._registration_date.isoformat(),
        }

    def change_password(self, new_password: str) -> None:
        if not isinstance(new_password, str) or len(new_password) < 4:
            raise ValueError(
                "new_password должен быть строкой длиной не менее 4 символов"
            )
        self._hashed_password = self._hash_password(new_password, self._salt)

    def verify_password(self, password: str) -> bool:
        hashed = self._hash_password(password, self._salt)
        return hashed == self._hashed_password

    @property
    def user_id(self) -> int:
        return self._user_id

    @property
    def username(self) -> str:
        return self._username

    @username.setter
    def username(self, value: str) -> None:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("username должен быть непустой строкой")
        self._username = value.strip()

    @property
    def hashed_password(self) -> str:
        """Хэш пароля (только чтение)."""
        return self._hashed_password

    @property
    def salt(self) -> str:
        """Соль пользователя."""
        return self._salt

    @salt.setter
    def salt(self, value: str) -> None:
        if not isinstance(value, str) or not value:
            raise ValueError("salt должна быть непустой строкой")
        self._salt = value

    @property
    def registration_date(self) -> datetime:
        """Дата регистрации (только чтение)."""
        return self._registration_date

    def to_dict(self) -> Dict[str, Any]:
        return {
            "user_id": self._user_id,
            "username": self._username,
            "hashed_password": self._hashed_password,
            "salt": self._salt,
            "registration_date": self._registration_date.isoformat(),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "User":
        reg = d.get("registration_date")
        reg_dt = datetime.fromisoformat(reg) if isinstance(reg, str) else None

        # Случай 1: уже хеширован
        if "hashed_password" in d:
            if not d.get("salt"):
                raise KeyError("Отсутствует 'salt' для 'hashed_password'")
            return cls(
                user_id=int(d["user_id"]),
                username=str(d["username"]),
                password=str(d["hashed_password"]),
                salt=str(d["salt"]),
                registration_date=reg_dt,
                prehashed=True,
            )

        # Случай 2: пришёл открытый пароль (legacy)
        if "password" not in d:
            raise KeyError("В словаре нет ни 'hashed_password', ни 'password'")

        return cls(
            user_id=int(d["user_id"]),
            username=str(d["username"]),
            password=str(d["password"]),
            salt=str(d["salt"]) if d.get("salt") else None,
            registration_date=reg_dt,
            prehashed=False,
        )


class Wallet:
    """
    Кошелёк одной валюты.

    Атрибуты:
        currency_code: str — код валюты (например, "USD", "BTC").
        _balance: float — баланс (>= 0.0).
    """

    def __init__(self, currency_code: str, balance: float = 0.0) -> None:
        if not isinstance(currency_code, str) or not currency_code.strip():
            raise ValueError("currency_code должен быть непустой строкой")
        self.currency_code = currency_code.upper()
        self.balance = balance  # через сеттер

    @property
    def balance(self) -> float:
        return self._balance

    @balance.setter
    def balance(self, value: float) -> None:
        if not isinstance(value, (int, float)):
            raise TypeError("balance должен быть числом")
        if value < 0:
            raise ValueError("balance не может быть отрицательным")
        self._balance = float(value)

    def deposit(self, amount: float) -> None:
        if not isinstance(amount, (int, float)):
            raise TypeError("сумма пополнения должна быть числом")
        if amount <= 0:
            raise ValueError("сумма пополнения должна быть положительной")
        self._balance += float(amount)

    def withdraw(self, amount: float) -> None:
        if not isinstance(amount, (int, float)):
            raise TypeError("сумма списания должна быть числом")
        if amount <= 0:
            raise ValueError("сумма списания должна быть положительной")
        if amount > self._balance:
            # Требуемый формат сообщения:
            raise InsufficientFundsError(
                available=self._balance,
                required=float(amount),
                code=self.currency_code,
            )
        self._balance -= float(amount)

    def get_balance_info(self) -> Dict[str, Any]:
        return {"currency_code": self.currency_code, "balance": self._balance}

    def to_dict(self) -> Dict[str, Any]:
        return {"currency_code": self.currency_code, "balance": self._balance}

    def to_compact_dict(self) -> Dict[str, float]:
        """Компактный формат: только баланс."""
        return {"balance": self._balance}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Wallet":
        code = (d.get("currency_code") or "").upper()
        bal = float(d.get("balance", 0.0))
        return cls(currency_code=code, balance=bal)


class Portfolio:
    """
    Портфель кошельков одного пользователя.

    Приватные атрибуты:
        _user_id: int — id пользователя.
        _wallets: dict[str, Wallet] — кошельки по кодам валют.
    """

    def __init__(
        self,
        user: User,
        wallets: Optional[Dict[str, Wallet]] = None,
    ) -> None:
        if not isinstance(user, User):
            raise TypeError("user должен быть экземпляром User")
        self._user = user
        self._user_id = user.user_id
        self._wallets: Dict[str, Wallet] = {}
        if wallets:
            for code, wallet in wallets.items():
                if not isinstance(wallet, Wallet):
                    raise TypeError(
                        "в словаре wallets должны быть объекты Wallet"
                        )
                self._wallets[code.upper()] = wallet

    @property
    def user(self) -> User:
        return self._user

    @property
    def wallets(self) -> Dict[str, Wallet]:
        return self._wallets.copy()

    def add_currency(self, currency_code: str) -> None:
        """Идемпотентно добавляет кошелёк (если нет)."""
        if not isinstance(currency_code, str) or not currency_code.strip():
            raise ValueError("currency_code должен быть непустой строкой")
        code = currency_code.upper()
        if code not in self._wallets:
            self._wallets[code] = Wallet(code)

    def get_wallet(self, currency_code: str) -> Wallet:
        code = currency_code.upper()
        try:
            return self._wallets[code]
        except KeyError as exc:
            raise WalletNotFoundError(code) from exc

    def get_total_value(self, base_currency: str = "USD") -> float:
        """
        Считает суммарную стоимость портфеля в заданной базовой валюте.
        Курсы заданы фиксированно для примера.
        """
        if not isinstance(base_currency, str) or not base_currency.strip():
            raise ValueError("base_currency должен быть непустой строкой")
        base_code = base_currency.upper()

        exchange_rates: Dict[str, float] = {
            "USD": 1.0,
            "EUR": 1.1,
            "BTC": 50_000.0,
            "ETH": 2_000.0,
        }
        if base_code not in exchange_rates:
            raise KeyError(f"неизвестная базовая валюта '{base_code}'")

        base_rate = exchange_rates[base_code]
        total_in_base = 0.0

        for code, wallet in self._wallets.items():
            bal = wallet.balance
            if bal == 0:
                continue
            if code not in exchange_rates:
                raise KeyError(f"отсутствует курс для валюты '{code}'")
            rate = exchange_rates[code]
            value_in_base = (bal * rate) / base_rate
            total_in_base += value_in_base

        return total_in_base

    def buy(
            self, currency_code: str, amount: float, price_in_usd: float
            ) -> None:
        """
        Покупка валюты за USD. Гарантирует наличие USD и целевой валюты.
        """
        if amount <= 0 or price_in_usd <= 0:
            raise ValueError(
                "amount и price_in_usd должны быть положительными"
                )

        self.add_currency("USD")
        self.add_currency(currency_code)

        usd = self.get_wallet("USD")
        asset = self.get_wallet(currency_code)

        cost = amount * price_in_usd
        usd.withdraw(cost)
        asset.deposit(amount)

    def sell(
            self, currency_code: str, amount: float, price_in_usd: float
            ) -> None:
        """
        Продажа валюты за USD. Гарантирует наличие USD, а продаваемая валюта
        должна существовать и иметь достаточный баланс.
        """
        if amount <= 0 or price_in_usd <= 0:
            raise ValueError(
                "amount и price_in_usd должны быть положительными"
                )

        self.add_currency("USD")
        usd = self.get_wallet("USD")

        asset = self.get_wallet(currency_code)
        asset.withdraw(amount)
        usd.deposit(amount * price_in_usd)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "user_id": self._user_id,
            "wallets": {
                code: w.to_compact_dict() for code, w in self._wallets.items()
            },
        }

    @classmethod
    def from_dict(cls, user: User, d: Dict[str, Any]) -> "Portfolio":
        """
        Ожидает формат из примера: словарь валют с объектами {"balance": ...}.
        """
        wallets_raw = d.get("wallets", {}) or {}
        wallets: Dict[str, Wallet] = {}
        for code, payload in wallets_raw.items():
            code_up = code.upper()
            bal = float(payload.get("balance", 0.0))
            wallets[code_up] = Wallet(currency_code=code_up, balance=bal)
        return cls(user=user, wallets=wallets)
