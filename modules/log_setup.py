"""
Structured JSON logging.

Writes one JSON object per line to a log file — the format Filebeat's json
input reads natively, so fields land in Elasticsearch as real, filterable
fields (ticket_id, user, action) rather than buried inside one long text
"message" string that only full-text search can reach.

This is deliberately just a file. The app never talks to Elasticsearch
directly — Filebeat, a separate process, tails the file and ships it. A slow
or unreachable Elasticsearch then affects Filebeat's backlog, never a
request in this app. Piping logs straight to Elasticsearch over HTTP from
inside a request handler would repeat the exact mistake this project already
made once with synchronous email: a dependency the app doesn't control
becomes a dependency every request blocks on.

This is an operational/security log, not the ticket audit trail already
visible in the UI (TicketDB.log_activity, stored in SQLite). The two overlap
in what they describe but serve different purposes: the DB trail is the
business record of what happened to a ticket; this is for correlating
requests, auth attempts, and errors across the whole app in one searchable
place. Logging the same event to both is intentional, not duplication to
avoid.
"""
import json
import logging
import logging.handlers
import os
import traceback

# Attributes a LogRecord always has. Anything else attached via
# logger.info(..., extra={...}) is the caller's structured field — this set
# is how the formatter tells "always there" apart from "attached on purpose".
_STANDARD_RECORD_FIELDS = {
    "name", "msg", "args", "levelname", "levelno", "pathname", "filename",
    "module", "exc_info", "exc_text", "stack_info", "lineno", "funcName",
    "created", "msecs", "relativeCreated", "thread", "threadName",
    "processName", "process", "taskName", "message",
}


class JsonFormatter(logging.Formatter):
    def format(self, record):
        entry = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        for key, value in record.__dict__.items():
            if key in _STANDARD_RECORD_FIELDS:
                continue
            entry[key] = value

        if record.exc_info:
            entry["exception"] = "".join(traceback.format_exception(*record.exc_info))

        # default=str: a field that isn't JSON-serialisable (an exception
        # object, a database row, whatever a future call site passes without
        # thinking about it) gets stringified instead of crashing the logger
        # entirely. A malformed log line is a minor loss; an exception
        # inside logging itself, raised from inside an exception handler, is
        # the kind of failure that's very easy to lose visibility into.
        return json.dumps(entry, default=str, ensure_ascii=False)


def configure_logging(log_dir="logs", filename="app.jsonl", level=logging.INFO):
    """
    Call once, at startup. Adds a rotating JSON file handler to the root
    logger alongside whatever's already there — this is additive, not a
    replacement. Console output (uvicorn's own request log, anything
    currently watched in a terminal) keeps working exactly as before.
    """
    os.makedirs(log_dir, exist_ok=True)
    path = os.path.join(log_dir, filename)

    handler = logging.handlers.RotatingFileHandler(
        path, maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    handler.setFormatter(JsonFormatter())
    handler.setLevel(level)

    root = logging.getLogger()
    root.addHandler(handler)
    if root.level > level or root.level == logging.NOTSET:
        root.setLevel(level)

    logging.getLogger(__name__).info(
        "Structured logging active", extra={"action": "logging_started", "log_path": path}
    )


def log_event(logger, level, message, **fields):
    """
    logger.info(message) with structured fields attached, in one call.

    Exists so every call site uses the same field names for the same
    concepts — ticket_id always ticket_id, never sometimes id or tid —
    which is what makes a Kibana query like action:"ticket_closed" actually
    work across every log line that used it.

    exc_info is pulled out rather than passed through extra: it's a real
    keyword argument to Logger.log(), and Python's logging module refuses
    any extra field whose name collides with a LogRecord attribute it
    already owns — passing it through extra doesn't silently misbehave, it
    raises KeyError, which would mean an exception handler's own logging
    call crashes at exactly the moment something has already gone wrong.
    """
    exc_info = fields.pop("exc_info", None)
    logger.log(level, message, extra=fields, exc_info=exc_info)
