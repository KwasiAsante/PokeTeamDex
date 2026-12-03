"""Admin UI browser logs (#406): the admin UI's counterpart of the backend's
``POST /logs/device``. admin.js sends script errors, unhandled promise
rejections and requests that never got an answer here; they're logged
under the ``admin_ui`` logger, so they reach stdout, the log file and Loki
(``job="admin_ui"``) with the service's own lines.

    POST /admin/logs    body: a JSON array of strings; X-Level: the batch's level

Needs a signed-in admin and the UI's ``X-Admin-UI`` header (401 otherwise),
like the admin API. A batch is capped so a looping error can't flood the logs.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Header, HTTPException, Request

from app.logs import BROWSER_LOGGER
from app.ui.session import UI_HEADER, current_admin

router = APIRouter(prefix="/admin", include_in_schema=False)
browser_log = logging.getLogger(BROWSER_LOGGER)

MAX_LINES = 50
MAX_LINE = 2000
LEVELS = {"DEBUG": logging.DEBUG, "INFO": logging.INFO, "WARNING": logging.WARNING,
          "ERROR": logging.ERROR, "CRITICAL": logging.CRITICAL}


@router.post("/logs")
async def client_logs(request: Request, x_level: str = Header(default="ERROR")) -> dict:
    admin = current_admin(request) if request.headers.get(UI_HEADER) == "1" else None
    if not admin:
        raise HTTPException(401, "sign in to the admin UI")
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(400, "body must be a JSON array of strings") from None
    if not isinstance(body, list) or any(not isinstance(s, str) for s in body):
        raise HTTPException(400, "body must be a JSON array of strings")
    level = LEVELS.get(x_level.upper(), logging.ERROR)
    for line in body[:MAX_LINES]:
        browser_log.log(level, "[%s] %s", admin, line[:MAX_LINE])
    if len(body) > MAX_LINES:
        browser_log.warning("[%s] %d more lines dropped", admin, len(body) - MAX_LINES)
    return {"message": "ok"}
