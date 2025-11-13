from __future__ import annotations

import functools
import logging
from datetime import datetime
from typing import Any, Callable, Dict, Optional

from valutatrade_hub.infra.settings import SettingsLoader


def _build_log_context(
    *,
    action: str,
    fn_name: str,
    args: tuple[Any, ...],
    kwargs: Dict[str, Any],
    result: Any,
    error: Optional[BaseException],
    default_base: str,
) -> Dict[str, Any]:
    """Собирает единый контекст для записи лога."""
    ctx: Dict[str, Any] = {
        "timestamp": datetime.utcnow().isoformat(timespec="seconds"),
        "action": action,
        "result": "ERROR" if error is not None else "OK",
        "user_id": None,
        "username": None,
        "currency": None,
        "amount": None,
        "rate": None,
        "base": None,
        "error_type": None,
        "error_message": None,
    }

    # --- user_id / username ---
    if action in ("REGISTER", "LOGIN"):
        username = kwargs.get("username")
        if username is None and len(args) >= 1:
            username = args[0]
        ctx["username"] = username
    elif action in ("BUY", "SELL"):
        user_id = kwargs.get("user_id")
        if user_id is None and len(args) >= 1:
            user_id = args[0]
        ctx["user_id"] = user_id

    # --- валютный контекст ---
    if action in ("BUY", "SELL"):
        currency = kwargs.get("currency_code")
        if currency is None and len(args) >= 2:
            currency = args[1]

        amount = kwargs.get("amount")
        if amount is None and len(args) >= 3:
            amount = args[2]

        ctx["currency"] = currency
        if isinstance(amount, (int, float)):
            ctx["amount"] = float(amount)
        else:
            ctx["amount"] = amount

        ctx["base"] = default_base

        # Для buy/sell результатом является цена (rate)
        if error is None and isinstance(result, (int, float)):
            ctx["rate"] = float(result)

    elif action == "GET_RATE":
        base = kwargs.get("base") or (args[0] if len(args) >= 1 else None)
        quote = kwargs.get("quote") or (args[1] if len(args) >= 2 else None)

        ctx["base"] = base
        ctx["currency"] = quote

        if error is None and isinstance(result, (list, tuple)) and result:
            # result = (rate, updated_at)
            rate = result[0]
            if isinstance(rate, (int, float)):
                ctx["rate"] = float(rate)

    # --- ошибки ---
    if error is not None:
        ctx["error_type"] = type(error).__name__
        ctx["error_message"] = str(error)

    return ctx


def _format_log_message(ctx: Dict[str, Any]) -> str:
    """
    Преобразует контекст в строку формата:

    BUY user_id=42 username='alice' currency='BTC'
    amount=0.0500 rate=59300.00 base='USD' result=OK ...
    """
    action = ctx.get("action", "")
    parts: list[str] = [action]

    def add(key: str, value: Any) -> None:
        if value is None:
            return
        if isinstance(value, str):
            parts.append(f"{key}='{value}'")
        elif isinstance(value, (int, float)):
            if key == "amount":
                parts.append(f"{key}={value:.4f}")
            elif key == "rate":
                parts.append(f"{key}={value:.2f}")
            else:
                parts.append(f"{key}={value}")
        else:
            parts.append(f"{key}={value!r}")

    # порядок полей в логе
    add("user_id", ctx.get("user_id"))
    add("username", ctx.get("username"))
    add("currency", ctx.get("currency"))
    add("amount", ctx.get("amount"))
    add("rate", ctx.get("rate"))
    add("base", ctx.get("base"))
    add("result", ctx.get("result"))
    add("error_type", ctx.get("error_type"))
    add("error_message", ctx.get("error_message"))
    add("timestamp", ctx.get("timestamp"))

    return " ".join(parts)


def log_action(action: str, *, verbose: bool = False) -> Callable:
    """
    Декоратор для логирования доменных операций.

    Поля лога:
      - timestamp (ISO, UTC)
      - action (BUY/SELL/REGISTER/LOGIN/GET_RATE)
      - user_id / username (если применимо)
      - currency, amount, rate, base (если применимо)
      - result (OK/ERROR)
      - error_type, error_message (при исключениях)

    verbose=True:
      - дополнительно пишет DEBUG-записи с args/kwargs и результатом.
    """
    logger = logging.getLogger("actions")
    settings = SettingsLoader()
    default_base = settings.get("DEFAULT_BASE_CURRENCY", "USD")

    def decorator(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            if verbose:
                logger.debug(
                    "CALL %s args=%r kwargs=%r", fn.__name__, args, kwargs
                    )

            try:
                result = fn(*args, **kwargs)
                ctx = _build_log_context(
                    action=action,
                    fn_name=fn.__name__,
                    args=args,
                    kwargs=kwargs,
                    result=result,
                    error=None,
                    default_base=default_base,
                )
                logger.info(_format_log_message(ctx))

                if verbose:
                    logger.debug("RESULT %s -> %r", fn.__name__, result)

                return result
            except Exception as exc:  # noqa: BLE001
                ctx = _build_log_context(
                    action=action,
                    fn_name=fn.__name__,
                    args=args,
                    kwargs=kwargs,
                    result=None,
                    error=exc,
                    default_base=default_base,
                )
                # Логируем структурированную запись с result=ERROR
                logger.info(_format_log_message(ctx))
                # И полный traceback отдельной записью
                logger.exception("Exception in %s", fn.__name__)
                raise

        return wrapper

    return decorator
