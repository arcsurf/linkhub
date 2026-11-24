"""Logs en texto (local) o JSON (nube: Loki, CloudWatch, Datadog…). Nunca se loguean tokens ni secretos."""

from __future__ import annotations

import json
import logging
import time

from .tenancy import current_tenant

_EXTRA = ("integration", "action", "execution_id", "connection_id", "provider")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        data = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)) + f".{int(record.msecs):03d}Z",
            "level": record.levelname.lower(),
            "logger": record.name,
            "msg": record.getMessage(),
            "tenant": current_tenant(),
        }
        for key in _EXTRA:
            if hasattr(record, key):
                data[key] = getattr(record, key)
        if record.exc_info:
            data["exc"] = self.formatException(record.exc_info)
        return json.dumps(data, ensure_ascii=False)


class TextFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        base = super().format(record)
        extras = " ".join(f"{k}={getattr(record, k)}" for k in _EXTRA if hasattr(record, k))
        return f"{base} {extras}".rstrip()


def setup_logging(fmt: str = "text", level: int = logging.INFO) -> None:
    log = logging.getLogger("linkhub")
    if getattr(log, "_linkhub_configured", False):
        return
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter() if fmt == "json"
                         else TextFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    log.addHandler(handler)
    log.setLevel(level)
    log.propagate = False
    log._linkhub_configured = True  # type: ignore[attr-defined]
