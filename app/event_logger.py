from __future__ import annotations

import json
import logging
import re
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
LOG_DIR = BASE_DIR / "logs"
EVENT_LOG_PATH = LOG_DIR / "system_events.log"
_EVENT_LINE_PATTERN = re.compile(
    r"^(?:\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} \| )?"
    r"(?P<timestamp>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} [+-]\d{4})"
    r" \| ACTION=(?P<action>.*?) \| REASON=(?P<reason>.*?)"
    r" \| DETAILS=(?P<details>\{.*\})$"
)


def get_event_log_path() -> Path:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    EVENT_LOG_PATH.touch(exist_ok=True)
    return EVENT_LOG_PATH


def _ensure_event_handler() -> logging.Logger:
    logger = logging.getLogger("farm-control.events")
    logger.setLevel(logging.INFO)
    logger.propagate = False

    log_path = get_event_log_path()
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()

    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(
        logging.Formatter("%(asctime)s | %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    )
    logger.addHandler(file_handler)

    return logger


EVENT_LOGGER = _ensure_event_handler()


def log_system_event(
    action: str,
    reason: str | None = None,
    details: dict[str, Any] | None = None,
    level: str = "INFO",
) -> None:
    """Escribe un evento del sistema con fecha, acción y motivo claro."""
    log_path = get_event_log_path()
    if not log_path.exists():
        log_path.touch(exist_ok=True)

    logger = _ensure_event_handler()
    timestamp = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S %z")
    payload = {
        "timestamp": timestamp,
        "action": str(action).upper(),
        "reason": reason or "UNKNOWN",
        "details": details or {},
    }
    message = f"{payload['timestamp']} | ACTION={payload['action']} | REASON={payload['reason']} | DETAILS={json.dumps(payload['details'], ensure_ascii=False, default=str)}"
    logger.log(getattr(logging, level.upper(), logging.INFO), message)


def read_recent_events(limit: int = 10) -> list[dict[str, Any]]:
    """Return the most recent structured system events, oldest first."""
    if limit < 1:
        raise ValueError("limit debe ser mayor que cero")

    log_path = get_event_log_path()
    with log_path.open(encoding="utf-8") as log_file:
        lines = deque(log_file, maxlen=limit)

    events = []
    for line in lines:
        match = _EVENT_LINE_PATTERN.fullmatch(line.rstrip("\r\n"))
        if match is None:
            raise ValueError(f"Formato de evento no reconocido en {log_path}")

        try:
            details = json.loads(match.group("details"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"Detalles JSON inválidos en {log_path}") from exc
        if not isinstance(details, dict):
            raise ValueError(f"Detalles de evento inválidos en {log_path}")

        events.append(
            {
                "timestamp": match.group("timestamp"),
                "action": match.group("action"),
                "reason": match.group("reason"),
                "details": details,
            }
        )
    return events
