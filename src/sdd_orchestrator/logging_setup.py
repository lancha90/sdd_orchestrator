from __future__ import annotations

import logging
import sys
from collections.abc import MutableMapping
from typing import Any

import structlog


def configure_logging(level: str = "INFO") -> None:
    log_level = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(
        level=log_level,
        format="%(message)s",
        stream=sys.stdout,
    )

    structlog.configure(
        wrapper_class=structlog.make_filtering_bound_logger(log_level),
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            _format_event,
        ],
        cache_logger_on_first_use=True,
    )


def _format_event(_: Any, method_name: str, event_dict: MutableMapping[str, Any]) -> str:
    timestamp = event_dict.pop("timestamp", "")
    level = event_dict.pop("level", method_name).upper()
    event = event_dict.pop("event", "")
    if event_dict:
        kv = ", ".join(f"{k}={_render(v)}" for k, v in event_dict.items())
        return f"{timestamp} {level} {event} [{kv}]"
    return f"{timestamp} {level} {event}"


def _render(value: Any) -> str:
    if isinstance(value, str):
        return value
    return repr(value)
