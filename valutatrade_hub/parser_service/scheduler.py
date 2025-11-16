from __future__ import annotations

import logging
import time

from valutatrade_hub.core.exceptions import ApiRequestError

from .updater import update_rates_once

log = logging.getLogger("parser_service.scheduler")


def run_scheduler(interval_seconds: int = 300) -> None:
    """Простой цикл периодического обновления курсов."""
    log.info("Starting parser scheduler, interval=%s sec", interval_seconds)
    while True:
        try:
            info = update_rates_once()
            log.info("Rates updated: %s", info)
        except ApiRequestError as exc:
            log.error("Rates update failed: %s", exc)
        except Exception:  # noqa: BLE001
            log.exception("Unexpected error during rates update")
        time.sleep(interval_seconds)
