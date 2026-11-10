"""JSON logs on stdout in the format Cloud Logging reads (severity, message, httpRequest, trace).

Cloud Run forwards stdout to Cloud Logging and turns each JSON line into a structured entry, so these fields can
be filtered (jsonPayload.endpoint="trends") and turned into log-based metrics. A traceback in the message lets
Error Reporting group the errors.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import traceback
from datetime import datetime, timezone

SEVERITY = {"WARNING": "WARNING", "ERROR": "ERROR", "CRITICAL": "CRITICAL", "INFO": "INFO", "DEBUG": "DEBUG"}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {"severity": SEVERITY.get(record.levelname, "DEFAULT"), "message": record.getMessage(),
                 "logger": record.name,
                 "time": datetime.fromtimestamp(record.created, timezone.utc).isoformat()}
        if record.exc_info:
            entry["message"] += "\n" + "".join(traceback.format_exception(*record.exc_info))
        entry.update(getattr(record, "fields", None) or {})
        return json.dumps(entry, default=str)


def setup(level: str | None = None) -> logging.Logger:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level or os.environ.get("LOG_LEVEL", "INFO"))
    logging.getLogger("uvicorn.access").disabled = True     # one JSON line per request comes from the app instead
    return logging.getLogger("vantagex.trend_api")


def trace_field(header: str | None) -> dict:
    """Links a log line to the Cloud Run request (X-Cloud-Trace-Context: TRACE_ID/SPAN_ID;o=1)."""
    project = os.environ.get("GOOGLE_CLOUD_PROJECT")
    if not header or not project:
        return {}
    return {"logging.googleapis.com/trace": f"projects/{project}/traces/{header.split('/')[0]}"}
