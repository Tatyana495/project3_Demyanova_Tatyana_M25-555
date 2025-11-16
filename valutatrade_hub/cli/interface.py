from __future__ import annotations

import argparse
import sys
from typing import Any, Dict, List, Tuple

from valutatrade_hub.core import usecases
from valutatrade_hub.core.currencies import _CURRENCY_REGISTRY
from valutatrade_hub.core.exceptions import (
    ApiRequestError,
    CurrencyNotFoundError,
    InsufficientFundsError,
)
from valutatrade_hub.infra.settings import SettingsLoader
from valutatrade_hub.parser_service.api_clients import (
    BaseApiClient,
    CoinGeckoClient,
    ExchangeRateApiClient,
)
from valutatrade_hub.parser_service.config import CRYPTO_ID_MAP
from valutatrade_hub.parser_service.config import DEFAULT_FIAT_BASE
from valutatrade_hub.parser_service.storage import load_rates_cache
from valutatrade_hub.parser_service.updater import RatesUpdater

_settings = SettingsLoader()
_BASE = (
    str(_settings.get("DEFAULT_BASE_CURRENCY", "USD")).strip().upper()
    or "USD"
)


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


class _EmptyClient(BaseApiClient):  # type: ignore[misc]
    """Клиент, который ничего не возвращает (для фильтрации источников)."""

    def fetch_rates(self) -> Tuple[Dict[str, float], str]:
        return {}, ""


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

    # обратный курс
    try:
        inv, _ = usecases.get_rate(quote, base)
        print(f"Обратный курс {quote}→{base}: {inv:.8g}")
    except Exception:  # noqa: BLE001
        pass


def cmd_update_rates(a: argparse.Namespace) -> None:
    """Запустить немедленное обновление курсов валют."""
    source = (a.source or "all").strip().lower()
    if source not in {"all", "coingecko", "exchangerate"}:
        _err(
            "Некорректное значение --source. "
            "Допустимо: all, coingecko, exchangerate."
        )
        sys.exit(1)

    # Настраиваем источники под фильтр
    if source == "all":
        updater = RatesUpdater()
        expect_fiat = True
        expect_crypto = True
    elif source == "coingecko":
        updater = RatesUpdater(
            fiat_client=_EmptyClient(),
            crypto_client=CoinGeckoClient(),
        )
        expect_fiat = False
        expect_crypto = True
    else:
        updater = RatesUpdater(
            fiat_client=ExchangeRateApiClient(),
            crypto_client=_EmptyClient(),
        )
        expect_fiat = True
        expect_crypto = False

    try:
        result = updater.run_update()
    except ApiRequestError as e:
        _err(f"Не удалось обновить курсы: {e}")
        _err("Проверьте соединение и логи parser_service.")
        sys.exit(1)

    fiat_count = int(result.get("fiat_count") or 0)
    crypto_count = int(result.get("crypto_count") or 0)
    pairs_count = int(result.get("pairs_count") or 0)
    last_refresh = result.get("last_refresh") or "unknown"

    had_error = (
        (expect_fiat and fiat_count == 0)
        or (expect_crypto and crypto_count == 0)
    )

    if had_error:
        print(
            "Update completed with errors. "
            "Check logs/parser_service for details."
        )
    else:
        print("Update successful.")

    print(
        "Fiat rates: {fiat}, crypto rates: {crypto}, "
        "total pairs in cache: {pairs}. ".format(
            fiat=fiat_count,
            crypto=crypto_count,
            pairs=pairs_count,
        )
        + "Last refresh: {ts}".format(ts=last_refresh)
    )


def _transform_pairs_to_base(
    pairs: Dict[str, Dict[str, Any]],
    base: str,
) -> Dict[str, Dict[str, Any]]:
    """Преобразовать пары *_USD в *_BASE (если BASE != DEFAULT_FIAT_BASE)."""
    base_up = base.strip().upper()
    if base_up == DEFAULT_FIAT_BASE:
        return pairs

    base_key = f"{base_up}_{DEFAULT_FIAT_BASE}"
    base_rec = pairs.get(base_key)
    if not isinstance(base_rec, dict):
        raise KeyError(base_up)

    try:
        base_rate = float(base_rec["rate"])
    except (TypeError, ValueError, KeyError) as exc:  # noqa: PERF203
        raise ValueError(f"Некорректный курс для базы '{base_up}'") from exc

    if base_rate <= 0:
        raise ValueError(f"Некорректный курс для базы '{base_up}'")

    new_pairs: Dict[str, Dict[str, Any]] = {}
    for key, rec in pairs.items():
        try:
            from_code, to_code = key.split("_", 1)
        except ValueError:
            continue
        if to_code != DEFAULT_FIAT_BASE:
            continue
        from_code = from_code.strip().upper()

        try:
            rate_fd = float(rec.get("rate", 0.0))
        except (TypeError, ValueError):
            continue

        if from_code == base_up:
            new_rate = 1.0
        else:
            new_rate = rate_fd / base_rate

        new_key = f"{from_code}_{base_up}"
        new_pairs[new_key] = {
            "rate": new_rate,
            "updated_at": rec.get("updated_at"),
            "source": rec.get("source"),
        }

    return new_pairs


def cmd_show_rates(a: argparse.Namespace) -> None:
    """Показать список актуальных курсов из локального кэша."""
    snapshot = load_rates_cache()
    if not snapshot or not isinstance(snapshot, dict):
        _err(
            "Локальный кеш курсов пуст. "
            "Выполните 'update-rates', чтобы загрузить данные."
        )
        sys.exit(1)

    pairs = snapshot.get("pairs") or {}
    if not isinstance(pairs, dict) or not pairs:
        _err(
            "Локальный кеш курсов пуст. "
            "Выполните 'update-rates', чтобы загрузить данные."
        )
        sys.exit(1)

    base = (a.base or DEFAULT_FIAT_BASE).strip().upper()

    try:
        pairs_view = _transform_pairs_to_base(pairs, base)
    except KeyError:
        _err(
            "Базовая валюта '{base}' не найдена в кеше. "
            "Сначала выполните 'update-rates'.".format(base=base)
        )
        sys.exit(1)
    except ValueError as e:
        _err(str(e))
        sys.exit(1)

    items: List[Tuple[str, Dict[str, Any]]] = sorted(
        pairs_view.items(),
        key=lambda kv: kv[0],
    )

    # фильтр по валюте
    cur_filter = (a.currency or "").strip().upper()
    if cur_filter:
        items = [
            (k, v)
            for (k, v) in items
            if k.startswith(cur_filter + "_")
        ]
        if not items:
            _err(
                "Курс для '{code}' не найден в кеше.".format(
                    code=cur_filter,
                )
            )
            sys.exit(1)

    # top — по криптовалютам
    if a.top is not None and a.top > 0:
        crypto_codes = set(CRYPTO_ID_MAP.keys())
        items = [
            (k, v)
            for (k, v) in items
            if k.split("_", 1)[0] in crypto_codes
        ]
        if not items:
            _err("Нет данных по криптовалютам в кеше.")
            sys.exit(1)
        items.sort(
            key=lambda kv: float(kv[1].get("rate", 0.0)),
            reverse=True,
        )
        items = items[: a.top]

    last_refresh = snapshot.get("last_refresh") or "unknown"
    print(
        "Rates from cache (updated at {ts}, base={base}):".format(
            ts=last_refresh,
            base=base,
        )
    )

    for key, rec in items:
        try:
            rate = float(rec.get("rate", 0.0))
        except (TypeError, ValueError):
            continue
        updated_at = rec.get("updated_at") or "unknown"
        source = rec.get("source") or "unknown"
        print(
            "- {pair}: {rate:.8g} "
            "(updated_at={ts}, source={src})".format(
                pair=key,
                rate=rate,
                ts=updated_at,
                src=source,
            )
        )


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

    p = sub.add_parser(
        "update-rates",
        help="обновить курсы из внешних API",
    )
    p.add_argument(
        "--source",
        required=False,
        type=str,
        choices=("all", "coingecko", "exchangerate"),
        default="all",
        help=(
            "источник данных (all, coingecko, exchangerate); "
            "по умолчанию all"
        ),
    )
    p.set_defaults(func=cmd_update_rates)

    p = sub.add_parser(
        "show-rates",
        help="показать кешированные курсы из rates.json",
    )
    p.add_argument(
        "--currency",
        required=False,
        type=str,
        help="фильтр по валюте (например, BTC)",
    )
    p.add_argument(
        "--top",
        required=False,
        type=int,
        help="N самых дорогих криптовалют",
    )
    p.add_argument(
        "--base",
        required=False,
        type=str,
        help=(
            "базовая валюта для отображения "
            f"(по умолчанию {DEFAULT_FIAT_BASE})"
        ),
    )
    p.set_defaults(func=cmd_show_rates)

    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
