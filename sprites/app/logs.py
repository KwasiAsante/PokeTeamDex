"""Logging (#406), the same three sinks as the backend's app/core/logging.py:

  • stdout — JSON lines (``docker compose logs``)
  • file   — rotating ``<LOG_DIR>/poketeamdex-sprites.log`` (default ``<DATA_DIR>/logs``)
  • Loki   — a background thread pushing batches to ``LOKI_URL`` (unset = off)

Loki labels: ``app="poketeamdex_sprites"``, ``level``, and ``job``: ``server``
for the service's own lines, ``admin_ui`` for the admin UI's browser logs
(``POST /admin/logs``, app/ui/client_logs.py).

Plus ``log_requests``, the request log: one line per request with its status
and time, and who made it for the admin API. Image hits, the admin UI's
static files and icons, and the import status poll are only logged when
they fail; there are hundreds of them per page.
"""

from __future__ import annotations

import json
import logging
import logging.handlers
import queue
import re
import threading
import time
import urllib.request
from datetime import datetime, timezone

from fastapi import FastAPI, Request

from app.config import Settings
from app.ui.session import UI_HEADER, current_admin

APP_LABEL = "poketeamdex_sprites"
FILE_NAME = "poketeamdex-sprites.log"
BROWSER_LOGGER = "admin_ui"  # the admin UI's browser logs; Loki job="admin_ui"

logger = logging.getLogger("app.requests")

# Logged only when they fail (status >= 400).
_QUIET = re.compile(r"^/files/|^/admin/static/|^/admin/pokemon/[^/]+/icon$|^/admin/logs$|^/v1/admin/import$")


# ── formatters ───────────────────────────────────────────────────────────────


def _ts(record: logging.LogRecord) -> str:
    return datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat()


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {"ts": _ts(record), "level": record.levelname, "logger": record.name, "msg": record.getMessage()}
        if record.exc_info:
            entry["exc"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False)


class PlainFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line = f"[{_ts(record)}] [{record.levelname.ljust(5)}] [{record.name}] {record.getMessage()}"
        if record.exc_info:
            line += "\n" + self.formatException(record.exc_info)
        return line


# ── Loki ─────────────────────────────────────────────────────────────────────


def push(loki_url: str, streams: dict[tuple[tuple[str, str], ...], list[tuple[int, str]]]) -> None:
    """One push of several streams (labels → (ns, line) values). Never raises:
    a Loki outage must not touch the service."""
    payload = {"streams": [{"stream": dict(labels), "values": [[str(ns), line] for ns, line in values]}
                           for labels, values in streams.items()]}
    try:
        req = urllib.request.Request(f"{loki_url.rstrip('/')}/loki/api/v1/push",
                                     data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=5).close()
    except Exception:
        pass


class LokiHandler(logging.Handler):
    """Buffers records and flushes them to Loki every 3 s or 20 records, from
    a daemon thread, so logging never waits on the network. Each batch is
    split into one stream per job and level."""

    BATCH_SIZE = 20
    FLUSH_INTERVAL = 3.0

    def __init__(self, loki_url: str, *, start: bool = True) -> None:
        super().__init__()
        self.loki_url = loki_url
        self.formatter = PlainFormatter()
        self._queue: queue.Queue[logging.LogRecord] = queue.Queue(maxsize=1000)
        if start:
            threading.Thread(target=self._worker, daemon=True, name="loki-flusher").start()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._queue.put_nowait(record)
        except queue.Full:
            pass  # dropped rather than blocking the request

    def _worker(self) -> None:
        while True:
            try:
                batch = [self._queue.get(timeout=self.FLUSH_INTERVAL)]
            except queue.Empty:
                continue
            while len(batch) < self.BATCH_SIZE:
                try:
                    batch.append(self._queue.get_nowait())
                except queue.Empty:
                    break
            self.flush_batch(batch)

    def streams(self, records: list[logging.LogRecord]) -> dict[tuple[tuple[str, str], ...], list[tuple[int, str]]]:
        out: dict[tuple[tuple[str, str], ...], list[tuple[int, str]]] = {}
        for i, r in enumerate(records):
            job = "admin_ui" if r.name == BROWSER_LOGGER else "server"
            labels = (("app", APP_LABEL), ("job", job), ("level", r.levelname))
            # +i keeps lines with the same timestamp in order (Loki drops exact duplicates).
            out.setdefault(labels, []).append((int(r.created * 1e9) + i, self.format(r)))
        return out

    def flush_batch(self, records: list[logging.LogRecord]) -> None:
        if records:
            push(self.loki_url, self.streams(records))


# ── setup ────────────────────────────────────────────────────────────────────


def setup_logging(settings: Settings) -> None:
    """Root logger → stdout, the rotating file and (with LOKI_URL) Loki.
    Calling it again replaces the handlers it added, never doubles them."""
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    for h in [h for h in root.handlers if getattr(h, "_sprites_log", False)]:
        root.removeHandler(h)
        h.close()

    stdout = logging.StreamHandler()
    stdout.setFormatter(JsonFormatter())
    handlers: list[logging.Handler] = [stdout]
    file_error = None
    try:
        settings.log_path.mkdir(parents=True, exist_ok=True)
        file = logging.handlers.RotatingFileHandler(settings.log_path / FILE_NAME, maxBytes=10 * 1024 * 1024,
                                                    backupCount=5, encoding="utf-8")
        file.setFormatter(PlainFormatter())
        handlers.append(file)
    except OSError as exc:  # a read-only volume still gets stdout and Loki
        file_error = exc
    if settings.loki_url:
        handlers.append(LokiHandler(settings.loki_url))
    for h in handlers:
        h._sprites_log = True  # type: ignore[attr-defined]
        root.addHandler(h)
    if file_error:
        logging.getLogger(__name__).warning("no log file in %s: %s", settings.log_path, file_error)

    # The request log below replaces uvicorn's access log.
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)


# ── request log ──────────────────────────────────────────────────────────────


def _actor(request: Request) -> str:
    """Who called the admin API: the signed-in admin's email, or "secret"."""
    if request.headers.get(UI_HEADER) == "1":
        return current_admin(request) or "signed out"
    return "secret" if request.headers.get("X-Admin-Secret") else "anonymous"


def install_request_log(app: FastAPI) -> None:
    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        path = request.url.path
        if path == "/health" or request.method == "OPTIONS":
            return await call_next(request)
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            ms = (time.perf_counter() - start) * 1000
            logger.exception("%s %s → 500 (%.0fms) unhandled error", request.method, path, ms)
            raise
        status = response.status_code
        if status < 400 and _QUIET.match(path):
            return response
        ms = (time.perf_counter() - start) * 1000
        level = logging.ERROR if status >= 500 else logging.WARNING if status >= 400 else logging.INFO
        who = f" by {_actor(request)}" if path.startswith("/v1/admin") else ""
        logger.log(level, "%s %s → %d (%.0fms)%s", request.method, path, status, ms, who)
        return response
