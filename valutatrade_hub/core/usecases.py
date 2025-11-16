from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from valutatrade_hub.core.currencies import get_currency
from valutatrade_hub.core.exceptions import ApiRequestError
from valutatrade_hub.core.models import Portfolio, User
from valutatrade_hub.decorators import log_action
from valutatrade_hub.infra.database import DatabaseManager
from valutatrade_hub.infra.settings import SettingsLoader

_db = DatabaseManager()
_settings = SettingsLoader()

_DEFAULT_BASE_CURRENCY = str(
    _settings.get("DEFAULT_BASE_CURRENCY", "USD")
).upper() or "USD"

_RATES_TTL_SECONDS = int(_settings.get("RATES_TTL_SECONDS", 300))


#  вспомогательные функции


def _find_user(
    users: List[Dict[str, Any]], username: str
) -> Optional[Dict[str, Any]]:
    """Поиск пользователя по username в списке словарей."""
    uname = (username or "").strip()
    for rec in users:
        if str(rec.get("username", "")).strip() == uname:
            return rec
    return None


def _next_user_id(users: List[Dict[str, Any]]) -> int:
    """Возвращает следующий доступный user_id."""
    return max((int(u.get("user_id", 0)) for u in users), default=0) + 1


def _load_portfolio_struct(user_id: int) -> Dict[str, Any]:
    """Возвращает «сырой» словарь портфеля для user_id или пустой шаблон."""
    portfolios = _db.portfolios()
    for p in portfolios:
        if int(p.get("user_id", -1)) == int(user_id):
            return p
    return {"user_id": user_id, "wallets": {}}


def _upsert_portfolio_struct(portfolio: Dict[str, Any]) -> None:
    """Добавляет или обновляет портфель в общем списке портфелей."""
    portfolios = _db.portfolios()
    for i, p in enumerate(portfolios):
        if int(p.get("user_id", -1)) == int(portfolio["user_id"]):
            portfolios[i] = portfolio
            _db.save_portfolios(portfolios)
            return
    portfolios.append(portfolio)
    _db.save_portfolios(portfolios)


def _load_rates() -> Dict[str, Any]:
    """Безопасная загрузка словаря курсов из кэша."""
    try:
        data = _db.rates()
    except Exception:  # noqa: BLE001
        return {}
    return data if isinstance(data, dict) else {}


def _parse_iso_utc(value: Optional[str]) -> Optional[datetime]:
    """Парсит ISO-строку во времени UTC, если возможно."""
    if not value:
        return None

    s = str(value)
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"

    try:
        return datetime.fromisoformat(s).astimezone(timezone.utc)
    except ValueError:
        return None


def _is_rates_cache_stale(rates: Dict[str, Any]) -> bool:
    """
    Проверяет, устарел ли кэш курсов исходя из last_refresh и TTL.

    Если last_refresh отсутствует или некорректен — считаем кэш валидным.
    """
    last_raw = rates.get("last_refresh")
    if not last_raw:
        return False

    last_dt = _parse_iso_utc(str(last_raw))
    if last_dt is None:
        return False

    now_utc = datetime.now(timezone.utc)
    age = now_utc - last_dt
    return age.total_seconds() > _RATES_TTL_SECONDS


def _refresh_rates_cache() -> Dict[str, Any]:
    """
    Пытается обновить кэш курсов через Parser Service.

    :raises ApiRequestError: если обновить курсы не удалось.
    """
    try:
        from valutatrade_hub.parser_service.updater import (
            update_rates_once,
        )
    except Exception as exc:  # noqa: BLE001
        raise ApiRequestError(
            f"Parser Service недоступен: {exc}"
        )

    try:
        update_rates_once()
    except ApiRequestError:
        # пробрасываем доменное исключение как есть
        raise
    except Exception as exc:  # noqa: BLE001
        raise ApiRequestError(
            f"Ошибка при обновлении курсов: {exc}"
        )

    rates = _load_rates()
    if not rates:
        raise ApiRequestError("Кэш курсов пуст после обновления")
    return rates


# операции с пользователями и сессией


@log_action("REGISTER", verbose=False)
def register_user(username: str, password: str) -> Tuple[int, str]:
    """
    Создаёт пользователя и пустой портфель.

    Ошибки:
        ValueError("Имя пользователя не может быть пустым")
        ValueError("Пароль должен быть не короче 4 символов")
        ValueError("Имя пользователя '<name>' уже занято")
    """
    if not isinstance(username, str) or not username.strip():
        raise ValueError("Имя пользователя не может быть пустым")
    if not isinstance(password, str) or len(password) < 4:
        raise ValueError("Пароль должен быть не короче 4 символов")

    users: List[Dict[str, Any]] = _db.users()
    if _find_user(users, username):
        raise ValueError(f"Имя пользователя '{username}' уже занято")

    user_id = _next_user_id(users)
    user = User(user_id=user_id, username=username.strip(), password=password)
    users.append(user.to_dict())
    _db.save_users(users)

    _upsert_portfolio_struct({"user_id": user_id, "wallets": {}})
    return user_id, user.username


@log_action("LOGIN", verbose=False)
def login_user(username: str, password: str) -> int:
    """
    Проверка логина/пароля и сохранение сессии.

    Возвращает:
        user_id

    Ошибки:
        ValueError("Пользователь '<name>' не найден")
        ValueError("Неверный пароль")
    """
    users: List[Dict[str, Any]] = _db.users()
    rec = _find_user(users, username)
    if rec is None:
        raise ValueError(f"Пользователь '{username}' не найден")

    if not rec.get("salt"):
        raise ValueError(
            "Повреждённый профиль пользователя: отсутствует 'salt'"
        )

    user = User(
        user_id=int(rec["user_id"]),
        username=str(rec["username"]),
        password=str(rec["hashed_password"]),
        salt=str(rec["salt"]),
        registration_date=datetime.fromisoformat(rec["registration_date"]),
        prehashed=True,
    )
    if not user.verify_password(password):
        raise ValueError("Неверный пароль")

    _db.save_session({"user_id": user.user_id, "username": user.username})
    return user.user_id


def current_session() -> Optional[Dict[str, Any]]:
    """
    Возвращает текущую сессию {user_id, username} или None,
    если пользователь не залогинен.
    """
    session = _db.session()
    if "user_id" in session and "username" in session:
        return session
    return None


def logout_user() -> None:
    """Сбрасывает текущую сессию."""
    _db.clear_session()


# операции с портфелем


def load_portfolio(user_id: int) -> Portfolio:
    """
    Загружает портфель пользователя как объект Portfolio.

    Ошибки:
        ValueError("Пользователь не найден") — если нет такого user_id.
    """
    raw = _load_portfolio_struct(user_id)
    users: List[Dict[str, Any]] = _db.users()
    rec = next(
        (u for u in users if int(u.get("user_id", -1)) == int(user_id)),
        None,
    )
    if rec is None:
        raise ValueError("Пользователь не найден")

    user = User(
        user_id=int(rec["user_id"]),
        username=str(rec["username"]),
        password=str(rec["hashed_password"]),
        salt=str(rec["salt"]),
        registration_date=datetime.fromisoformat(rec["registration_date"]),
        prehashed=True,
    )
    return Portfolio.from_dict(user, raw)


def save_portfolio(portfolio: Portfolio) -> None:
    """Сохраняет портфель в JSON (через DatabaseManager)."""
    _upsert_portfolio_struct(portfolio.to_dict())


# --- работа с курсами ---


@log_action("GET_RATE", verbose=False)
def get_rate(base: str, quote: str) -> Tuple[float, Optional[str]]:
    """
    Единый контракт получения курса base/quote.

    Источник: кэш data/rates.json формата:
        {
          "pairs": {
            "EUR_USD": {
              "rate": 1.0786,
              "updated_at": "...",
              "source": "ExchangeRate-API"
            },
            "BTC_USD": {
              "rate": 59337.21,
              "updated_at": "...",
              "source": "CoinGecko"
            }
          },
          "last_refresh": "...",
          "source": "ParserService"
        }

    Поддерживается:
      - прямая пара,
      - обратная пара (через 1/r),
      - расчёт через базовую валюту (например, USD).

    Возвращает:
        (rate, updated_at) — updated_at может быть None

    Ошибки:
        ValueError — некорректные коды валют (пустые строки)
        CurrencyNotFoundError — если код валюты не поддерживается
        KeyError   — курс для пары недоступен в кэше
        ApiRequestError — если кэш устарел и не удалось его обновить
    """
    base = (base or "").strip().upper()
    quote = (quote or "").strip().upper()
    if not base or not quote:
        raise ValueError("Коды валют не должны быть пустыми")

    # Валидация кодов валют через реестр (currencies.py)
    get_currency(base)
    get_currency(quote)

    rates = _load_rates()
    if _is_rates_cache_stale(rates):
        rates = _refresh_rates_cache()

    pairs = rates.get("pairs") or {}
    if not isinstance(pairs, dict):
        pairs = {}

    def _direct(b: str, q: str) -> Optional[Tuple[float, Optional[str]]]:
        node = pairs.get(f"{b}_{q}")
        if isinstance(node, dict) and "rate" in node:
            return float(node["rate"]), node.get("updated_at")
        return None

    # Прямая пара
    direct = _direct(base, quote)
    if direct:
        return direct

    # Обратная пара
    inverse = _direct(quote, base)
    if inverse:
        r, ts = inverse
        return 1.0 / r, ts

    # Через DEFAULT_BASE_CURRENCY (обычно USD), если обе не она
    pivot = _DEFAULT_BASE_CURRENCY
    if base != pivot and quote != pivot:
        b_pivot = _direct(base, pivot)
        if not b_pivot:
            tmp = _direct(pivot, base)
            b_pivot = (1.0 / tmp[0], tmp[1]) if tmp else None

        q_pivot = _direct(quote, pivot)
        if not q_pivot:
            tmp = _direct(pivot, quote)
            q_pivot = (1.0 / tmp[0], tmp[1]) if tmp else None

        if b_pivot and q_pivot:
            rate = b_pivot[0] / q_pivot[0]
            ts = rates.get("last_refresh") or b_pivot[1] or q_pivot[1]
            return rate, ts

    raise KeyError(f"Нет курса для пары {base}/{quote} в rates.json")


# --- операции BUY / SELL ---


@log_action("BUY", verbose=True)
def buy_currency(user_id: int, currency_code: str, amount: float) -> float:
    """
    Покупка валюты за базовую валюту (по умолчанию USD) по курсу X_BASE.

    Действия:
      - валидирует amount > 0;
      - валидирует код валюты через get_currency();
      - берёт курс (X→BASE);
      - гарантирует наличие кошельков BASE и X;
      - списывает BASE, зачисляет X (через Portfolio.buy);
      - сохраняет портфель.

    Возвращает:
      price (BASE за 1 единицу валюты X).

    Возможные исключения:
      ValueError — некорректный код валюты или неположительная сумма.
      CurrencyNotFoundError — если валюта не поддерживается.
      KeyError — если курс недоступен.
      ApiRequestError — если кэш устарел и не удалось обновить курсы.
      InsufficientFundsError — если недостаточно средств в базовой валюте.
    """
    code = (currency_code or "").strip().upper()
    if not code:
        raise ValueError("Код валюты не должен быть пустым")
    if amount <= 0:
        raise ValueError("Сумма должна быть положительной")

    # Валидация валюты
    get_currency(code)

    # Берём курс X -> BASE (обычно USD)
    price, _ = get_rate(code, _DEFAULT_BASE_CURRENCY)

    portfolio = load_portfolio(user_id)
    if _DEFAULT_BASE_CURRENCY not in portfolio.wallets:
        portfolio.add_currency(_DEFAULT_BASE_CURRENCY)
    if code not in portfolio.wallets:
        portfolio.add_currency(code)

    portfolio.buy(code, amount, price_in_usd=price)
    save_portfolio(portfolio)
    return price


@log_action("SELL", verbose=True)
def sell_currency(user_id: int, currency_code: str, amount: float) -> float:
    """
    Продажа валюты за базовую валюту
    (по умолчанию USD) по курсу X_BASE из кэша.

    Действия:
      - валидирует входные данные;
      - валидирует код валюты через get_currency();
      - берёт курс X→BASE;
      - гарантирует наличие кошелька BASE;
      - проверяет наличие кошелька для продаваемой валюты
        и достаточность средств
        (через Portfolio.sell / Wallet.withdraw, при нехватке
        — InsufficientFundsError);
      - сохраняет портфель.

    Возвращает:
      price (BASE за 1 единицу валюты X).

    Ошибки:
        ValueError("Сумма должна быть положительной") — если amount <= 0
        ValueError("Код валюты не должен быть пустым") — если код пустой
        CurrencyNotFoundError — если валюта не поддерживается.
        InsufficientFundsError — если недостаточно продаваемой валюты
        KeyError — если курс недоступен
        ApiRequestError — если кэш устарел и не удалось обновить курсы.
    """
    code = (currency_code or "").strip().upper()
    if not code:
        raise ValueError("Код валюты не должен быть пустым")
    if amount <= 0:
        raise ValueError("Сумма должна быть положительной")

    # Валидация валюты 
    get_currency(code)

    price, _ = get_rate(code, _DEFAULT_BASE_CURRENCY)

    portfolio = load_portfolio(user_id)
    if _DEFAULT_BASE_CURRENCY not in portfolio.wallets:
        portfolio.add_currency(_DEFAULT_BASE_CURRENCY)

    portfolio.sell(code, amount, price_in_usd=price)
    save_portfolio(portfolio)
    return price
