"""Structured JSON logs. Only whitelisted fields are emitted: no prompts, outputs, keys or headers."""
import json
import logging
import sys

SAFE_EXTRA = {"action", "entity_type", "status", "duration_ms", "path", "method", "status_code", "count", "reason"}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {"ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"), "level": record.levelname,
                   "logger": record.name, "event": record.getMessage()}
        payload.update({k: v for k, v in record.__dict__.items() if k in SAFE_EXTRA})
        if record.exc_info:
            payload["exc_type"] = record.exc_info[0].__name__ if record.exc_info[0] else None
        return json.dumps(payload)


def configure() -> None:
    root = logging.getLogger("wfstudio")
    if root.handlers:
        return
    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(JsonFormatter())
    root.addHandler(h)
    root.setLevel(logging.INFO)
    root.propagate = False
