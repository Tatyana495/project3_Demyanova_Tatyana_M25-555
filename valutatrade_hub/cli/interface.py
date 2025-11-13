# команды

from __future__ import annotations

import argparse
import sys
from typing import Any, Dict

from valutatrade_hub.core import usecases
from valutatrade_hub.core.exceptions import (
    InsufficientFundsError,
    CurrencyNotFoundError,
    ApiRequestError,
)
from valutatrade_hub.core.currencies import _CURRENCY_REGISTRY
from valutatrade_hub.infra.settings import SettingsLoader


# конфигурация

_settings = SettingsLoader()
_BASE = (
    str(_settings.get("DEFAULT_BASE_CURRENCY", "USD")).strip().upper()
    or "USD"
)


#  утилиты вывода


def _err(msg: str) -> None:
    print(msg, file=sys.stderr)


def _need_session() -> Dict[str, Any]:
    sess = usecases.current_session()
    if not sess:
        _err("Сначала выполните login")
        sys.exit(1)
    return sess


def _fmt_amount(code: str, value: float) -> str:
    # для крипты печатаем 4 знака, для прочего — 2
    crypto_like = {"BTC", "ETH"}
    prec = 4 if code.upper() in crypto_like else 2
    return f"{value:.{prec}f}"


# команды


def cmd_register(a: argparse.Namespace) -> None:
    try:
        uid, uname = usecases.register_user(a.username, a.password)
    except ValueError as e:
        _err(str(e))
        sys.exit(1)

    print(
        "Пользователь '{uname}' зарегистрирован (id={uid}). "
        "Войдите: login --username {uname} --password ****".format(
            uname=uname,
            uid=uid,
        )
    )


def cmd_login(a: argparse.Namespace) -> None:
    try:
        usecases.login_user(a.username, a.password)
    except ValueError as e:
        # различаем «нет такого пользователя» и «неверный пароль» по тексту
        _err(str(e))
        sys.exit(1)
    print(f"Вы вошли как '{a.username}'")


def cmd_list_currencies(a: argparse.Namespace) -> None:  # noqa: ARG001
    """Показать список поддерживаемых валют из реестра."""
    if not _CURRENCY_REGISTRY:
        print("Реестр валют пуст.")
        return

    print("Поддерживаемые валюты:")
    for code in sorted(_CURRENCY_REGISTRY.keys()):
        cur = _CURRENCY_REGISTRY[code]
        try:
            info = cur.get_display_info()
        except Exception:  # noqa: BLE001
            info = f"{code} — {getattr(cur, 'name', '')}"
        print(f"- {info}")


def cmd_show_portfolio(a: argparse.Namespace) -> None:
    sess = _need_session()
    base = (a.base or _BASE).strip().upper()

    try:
        portfolio = usecases.load_portfolio(sess["user_id"])
    except Exception as e:  # noqa: BLE001
        _err(str(e))
        sys.exit(1)

    wallets = portfolio.wallets
    if not wallets:
        print("Портфель пуст.")
        return

    print(f"Портфель пользователя '{sess['username']}' (база: {base}):")

    total_base = 0.0
    for code in sorted(wallets.keys()):
        bal = wallets[code].balance
        # стоимость в базовой валюте
        if code.upper() == base:
            rate = 1.0
        else:
            try:
                rate, _ts = usecases.get_rate(code, base)
            except CurrencyNotFoundError as e:
                _err(str(e))
                sys.exit(1)
            except ApiRequestError as e:
                _err(f"Не удалось обновить курсы: {e}")
                _err("Повторите попытку позже.")
                sys.exit(1)
            except KeyError:
                _err(f"Нет курса для пары {code}/{base} в кэше.")
                sys.exit(1)
            except Exception as e:  # noqa: BLE001
                _err(str(e))
                sys.exit(1)

        value_in_base = bal * rate
        total_base += value_in_base
        print(
            "- {code}: {bal}  → {val} {base}".format(
                code=code,
                bal=_fmt_amount(code, bal),
                val=_fmt_amount(base, value_in_base),
                base=base,
            )
        )

    print("-" * 33)
    print(f"ИТОГО: {_fmt_amount(base, total_base)} {base}")


def cmd_buy(a: argparse.Namespace) -> None:
    sess = _need_session()
    code = a.currency.strip().upper()
    try:
        amount = float(a.amount)
    except Exception:  # noqa: BLE001
        _err("'amount' должен быть положительным числом")
        sys.exit(1)
    if amount <= 0:
        _err("'amount' должен быть положительным числом")
        sys.exit(1)

    # баланс до операции
    before = 0.0
    p = usecases.load_portfolio(sess["user_id"])
    if code in p.wallets:
        before = p.wallets[code].balance

    try:
        price = usecases.buy_currency(sess["user_id"], code, amount)
    except ValueError as e:
        _err(str(e))
        sys.exit(1)
    except CurrencyNotFoundError as e:
        _err(str(e))
        _err(
            "Проверьте код валюты или используйте "
            "'get-rate' / 'list-currencies'."
        )
        sys.exit(1)
    except InsufficientFundsError as e:
        _err(str(e))
        _err(
            "Пополните баланс в базовой валюте "
            f"({_BASE}) и повторите попытку."
        )
        sys.exit(1)
    except ApiRequestError as e:
        _err(f"Не удалось получить актуальный курс: {e}")
        _err("Попробуйте повторить команду позже.")
        sys.exit(1)
    except KeyError:
        _err(f"Не удалось получить курс для {code}→{_BASE}")
        sys.exit(1)
    except Exception as e:  # noqa: BLE001
        _err(str(e))
        sys.exit(1)

    # баланс после
    p2 = usecases.load_portfolio(sess["user_id"])
    after = p2.wallets[code].balance

    total = price * amount
    print(
        "Покупка выполнена: {amount} {code} по курсу "
        "{price:.2f} {base}/{code}".format(
            amount=_fmt_amount(code, amount),
            code=code,
            price=price,
            base=_BASE,
        )
    )
    print("Изменения в портфеле:")
    print(
        "- {code}: было {before} → стало {after}".format(
            code=code,
            before=_fmt_amount(code, before),
            after=_fmt_amount(code, after),
        )
    )
    print(
        "Оценочная стоимость покупки: {total} {base}".format(
            total=_fmt_amount(_BASE, total),
            base=_BASE,
        )
    )


def cmd_sell(a: argparse.Namespace) -> None:
    sess = _need_session()
    code = a.currency.strip().upper()
    try:
        amount = float(a.amount)
    except Exception:  # noqa: BLE001
        _err("'amount' должен быть положительным числом")
        sys.exit(1)
    if amount <= 0:
        _err("'amount' должен быть положительным числом")
        sys.exit(1)

    p = usecases.load_portfolio(sess["user_id"])
    if code not in p.wallets:
        _err(
            "У вас нет кошелька '{code}'. "
            "Кошелёк создаётся автоматически при первой покупке.".format(
                code=code
            )
        )
        sys.exit(1)

    before = p.wallets[code].balance

    try:
        price = usecases.sell_currency(sess["user_id"], code, amount)
    except ValueError as e:
        _err(str(e))
        sys.exit(1)
    except CurrencyNotFoundError as e:
        _err(str(e))
        _err(
            "Проверьте код валюты или используйте "
            "'get-rate' / 'list-currencies'."
        )
        sys.exit(1)
    except InsufficientFundsError as e:
        _err(str(e))
        _err("Уменьшите сумму продажи или пополните баланс этой валюты.")
        sys.exit(1)
    except ApiRequestError as e:
        _err(f"Не удалось получить актуальный курс: {e}")
        _err("Попробуйте повторить команду позже.")
        sys.exit(1)
    except KeyError:
        _err(f"Не удалось получить курс для {code}→{_BASE}")
        sys.exit(1)
    except Exception as e:  # noqa: BLE001
        _err(str(e))
        sys.exit(1)

    p2 = usecases.load_portfolio(sess["user_id"])
    after = p2.wallets[code].balance

    total = price * amount
    print(
        "Продажа выполнена: {amount} {code} по курсу "
        "{price:.2f} {base}/{code}".format(
            amount=_fmt_amount(code, amount),
            code=code,
            price=price,
            base=_BASE,
        )
    )
    print("Изменения в портфеле:")
    print(
        "- {code}: было {before} → стало {after}".format(
            code=code,
            before=_fmt_amount(code, before),
            after=_fmt_amount(code, after),
        )
    )
    print(
        "Оценочная выручка: {total} {base}".format(
            total=_fmt_amount(_BASE, total),
            base=_BASE,
        )
    )


def cmd_get_rate(a: argparse.Namespace) -> None:
    base = a.from_code.strip().upper()
    quote = a.to_code.strip().upper()
    if not base or not quote:
        _err("Коды валют не должны быть пустыми")
        sys.exit(1)

    try:
        rate, ts = usecases.get_rate(base, quote)
    except CurrencyNotFoundError as e:
        _err(str(e))
        _err(
            "Одна из валют не поддерживается. "
            "Проверьте код или используйте 'list-currencies'."
        )
        sys.exit(1)
    except ApiRequestError as e:
        _err(f"Ошибка при обновлении курсов: {e}")
        _err("Попробуйте повторить запрос позже.")
        sys.exit(1)
    except KeyError:
        _err(f"Курс {base}→{quote} недоступен в кэше.")
        _err("Курсы ещё не были загружены или пара не поддерживается.")
        sys.exit(1)
    except Exception as e:  # noqa: BLE001
        _err(str(e))
        sys.exit(1)

    ts_part = f" (обновлено: {ts})" if ts else ""
    print(f"Курс {base}→{quote}: {rate:.8g}{ts_part}")

    # обратный курс, если возможно
    try:
        inv, _ = usecases.get_rate(quote, base)
        print(f"Обратный курс {quote}→{base}: {inv:.8g}")
    except Exception:  # noqa: BLE001
        pass


# парсер аргументов


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="valutatrade-cli",
        description=(
            "Регистрация, вход, портфель, операции и курсы валют."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("register", help="регистрация пользователя")
    p.add_argument("--username", required=True, type=str)
    p.add_argument("--password", required=True, type=str)
    p.set_defaults(func=cmd_register)

    p = sub.add_parser("login", help="вход в систему")
    p.add_argument("--username", required=True, type=str)
    p.add_argument("--password", required=True, type=str)
    p.set_defaults(func=cmd_login)

    p = sub.add_parser(
        "list-currencies",
        help="показать список поддерживаемых валют",
    )
    p.set_defaults(func=cmd_list_currencies)

    p = sub.add_parser(
        "show-portfolio",
        help="показать портфель и стоимость",
    )
    p.add_argument(
        "--base",
        required=False,
        type=str,
        default=_BASE,
        help=f"базовая валюта (по умолчанию {_BASE})",
    )
    p.set_defaults(func=cmd_show_portfolio)

    p = sub.add_parser(
        "buy",
        help=(
            "купить валюту за базовую валюту "
            f"(по умолчанию {_BASE})"
        ),
    )
    p.add_argument("--currency", required=True, type=str)
    p.add_argument("--amount", required=True, type=float)
    p.set_defaults(func=cmd_buy)

    p = sub.add_parser(
        "sell",
        help=(
            "продать валюту за базовую валюту "
            f"(по умолчанию {_BASE})"
        ),
    )
    p.add_argument("--currency", required=True, type=str)
    p.add_argument("--amount", required=True, type=float)
    p.set_defaults(func=cmd_sell)

    p = sub.add_parser(
        "get-rate",
        help="получить курс одной валюты к другой",
    )
    p.add_argument("--from", dest="from_code", required=True, type=str)
    p.add_argument("--to", dest="to_code", required=True, type=str)
    p.set_defaults(func=cmd_get_rate)

    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
