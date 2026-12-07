from __future__ import annotations

import ctypes
import logging
import time
from datetime import UTC, datetime, timedelta
from logging.handlers import RotatingFileHandler

from health.sync import DEFAULT_DB, UK, login_sync_is_due, sync_health


MUTEX_NAME = "Local\\LittleMeMiFitnessSync"
ERROR_ALREADY_EXISTS = 183
LOG_PATH = DEFAULT_DB.parent / "health_sync.log"


def acquire_single_instance() -> object | None:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if not handle or ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        return None
    return handle


def configure_logging() -> logging.Logger:
    logger = logging.getLogger("little_me.health")
    logger.setLevel(logging.INFO)
    handler = RotatingFileHandler(
        LOG_PATH, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)sZ %(levelname)s %(message)s"))
    handler.formatter.converter = time.gmtime
    logger.addHandler(handler)
    return logger


def next_schedule(now: datetime | None = None) -> datetime:
    local = (now or datetime.now(UK)).astimezone(UK)
    candidates = [
        local.replace(hour=12, minute=0, second=0, microsecond=0),
        local.replace(hour=23, minute=0, second=0, microsecond=0),
    ]
    future = [candidate for candidate in candidates if candidate > local]
    if future:
        return min(future)
    tomorrow = local.date() + timedelta(days=1)
    return datetime(tomorrow.year, tomorrow.month, tomorrow.day, 12, tzinfo=UK)


def run_due_sync(logger: logging.Logger) -> None:
    due, last, scheduled = login_sync_is_due(DEFAULT_DB)
    if not due:
        logger.info(
            "sync not due last_success_utc=%s last_scheduled_utc=%s",
            last.isoformat() if last else "none",
            scheduled.isoformat(),
        )
        return
    try:
        result = sync_health(DEFAULT_DB)
    except Exception as exc:
        # Log only the exception class; upstream messages could contain private URLs.
        logger.error("sync failed error_type=%s", type(exc).__name__)
        return
    logger.info(
        "sync success start=%s end=%s heart_rate_processed=%s "
        "sleep_sessions_processed=%s sleep_stages_processed=%s daily_activity_processed=%s",
        result["start"], result["end"], result["heart_rate"],
        result["sleep_sessions"], result["sleep_stages"], result["daily_activity"],
    )


def main() -> None:
    mutex = acquire_single_instance()
    if mutex is None:
        return
    logger = configure_logging()
    logger.info("daemon started schedule=Europe/London@12:00,23:00")
    run_due_sync(logger)
    while True:
        target = next_schedule()
        delay = max(1.0, (target - datetime.now(UK)).total_seconds())
        logger.info("waiting next_run_local=%s", target.isoformat())
        time.sleep(delay)
        run_due_sync(logger)


if __name__ == "__main__":
    main()

