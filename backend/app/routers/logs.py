from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Query, Request

from app.core.config import settings
from app.core.deps import CurrentUser
from app.core.loki import push_async
from app.core.openapi import enum_schema

router = APIRouter(prefix="/logs", tags=["logs"])


LEVELS = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL", "UNKNOWN"]

# The body is read by hand (so a bad body gets a 400, not a 422); this tells
# /docs what to send.
_LOG_LINES_BODY = {
    "requestBody": {
        "required": True,
        "content": {"application/json": {
            "schema": {"type": "array", "items": {"type": "string"}},
            "example": ["2026-01-01T12:00:00Z [INFO] app started", "2026-01-01T12:00:05Z [INFO] sync ok"],
        }},
    }
}


@router.post("/device", summary="Forward device logs to Loki", openapi_extra=_LOG_LINES_BODY)
async def device_logs(
    request: Request,
    current_user: CurrentUser,
    app_name: str = Query(default="poketeamdex", description="Loki `app` label."),
    x_device_id: str = Header(..., description="Unique identifier for the sending device (max 64 characters). Used as a Loki label."),
    x_level: Annotated[str, Header(description="Log level of the batch (Loki `level` label)."),
                       enum_schema(LEVELS, "UNKNOWN")] = "UNKNOWN",
) -> dict:
    """Accept a JSON array of log lines from a Flutter device and push to Loki.

    Body: a JSON array of strings, one per log line. Lines are labelled with
    the device, level and app. Returns 400 for any other body, or for an
    `X-Device-Id` longer than 64 characters.
    """
    if len(x_device_id) > 64:
        raise HTTPException(status_code=400, detail="x-device-id must be 64 characters or fewer")

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Body must be a JSON array of strings")

    if not isinstance(body, list) or any(not isinstance(s, str) for s in body):
        raise HTTPException(status_code=400, detail="Body must be a JSON array of strings")

    if body:
        await push_async(
            loki_url=settings.loki_url,
            labels={
                "job": "device",
                "device_id": x_device_id,
                "level": x_level.upper(),
                "app": app_name,
            },
            lines=body,
        )

    return {"message": "ok"}
