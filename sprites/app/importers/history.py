"""The last import run (#359), for the admin UI's Imports page.

``run_imports`` writes ``imports/last-run.json`` when a run ends, whether
it came from the command line or the admin API, so the page shows it after
a restart too (the admin API's job only lives in memory).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from app.config import Settings
from app.importers.revisions import _write_json


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _path(settings: Settings) -> Path:
    return settings.data_dir / "imports" / "last-run.json"


def record(settings: Settings, run: dict) -> None:
    _write_json(_path(settings), run)


def last_run(settings: Settings) -> dict | None:
    path = _path(settings)
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
