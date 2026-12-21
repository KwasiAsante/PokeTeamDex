"""Optional Discord notifications for the API's own alerts (#558), sent to
``DISCORD_WEBHOOK_URL`` (unset = alerts are only logged).

Modelled on the sprite service's notifier (``sprites/app/notify.py``): a
notification never fails its caller, problems come back as a warning string,
and the webhook URL (a secret) never appears in it.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

import httpx

logger = logging.getLogger(__name__)

TIMEOUT = 10.0
MAX_RATE_LIMIT_WAIT = 5.0

BLUE, GREEN, ORANGE, RED = 0x3498DB, 0x2ECC71, 0xE67E22, 0xE74C3C

# Discord's embed limits.
TITLE_MAX, DESCRIPTION_MAX, FIELD_MAX = 256, 4096, 1024


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


class Notifier:
    def __init__(self, url: str, *, transport: httpx.AsyncBaseTransport | None = None):
        self.url = url
        self.transport = transport

    @property
    def enabled(self) -> bool:
        return bool(self.url)

    async def send(self, title: str, description: str = "", *, color: int = BLUE,
                   fields: dict[str, str] | None = None) -> str | None:
        """Post one embed (also logged). Returns None when sent or disabled,
        else a warning."""
        logger.info("alert: %s%s", title, f" — {description}" if description else "")
        if not self.enabled:
            return None
        embed = {
            "title": _clip(title, TITLE_MAX),
            "color": color,
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "fields": [{"name": _clip(k, 256), "value": _clip(v or "—", FIELD_MAX), "inline": len(v) < 40}
                       for k, v in (fields or {}).items()][:25],
        }
        if description:
            embed["description"] = _clip(description, DESCRIPTION_MAX)
        payload = {"username": "PokeTeamDex API", "embeds": [embed],
                   "allowed_mentions": {"parse": []}}  # never ping anyone
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT, transport=self.transport) as client:
                resp = await client.post(self.url, json=payload)
                if resp.status_code == 429:  # rate limited: wait once, as asked
                    wait = float(_json(resp).get("retry_after", 1.0))
                    await asyncio.sleep(min(max(wait, 0.0), MAX_RATE_LIMIT_WAIT))
                    resp = await client.post(self.url, json=payload)
        except httpx.HTTPError as exc:
            warning = f"Discord notification failed: {exc.__class__.__name__}: " + \
                str(exc).replace(self.url, "<webhook>")
            logger.warning(warning)
            return warning
        if resp.status_code >= 300:
            warning = f"Discord notification failed: HTTP {resp.status_code}"
            logger.warning(warning)
            return warning
        return None


def _json(resp: httpx.Response) -> dict:
    try:
        body = resp.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}
