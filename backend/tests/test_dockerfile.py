"""The image must point the app at the shared data it copies in (#403):
SHARED_DIR / PS_DATA_DIR default to ../shared, which misses /app/shared."""

import re
from pathlib import Path

DOCKERFILE = Path(__file__).resolve().parents[1] / "Dockerfile"


def _env(text: str) -> dict[str, str]:
    env = {}
    for line in re.findall(r"^ENV\s+(.+?)(?<!\\)$", text.replace("\\\n", " "), flags=re.M):
        env.update(dict(re.findall(r"(\w+)=(\S+)", line)))
    return env


def test_image_sets_shared_data_dirs_to_where_it_copies_them():
    text = DOCKERFILE.read_text()
    assert "COPY shared/ /app/shared/" in text
    env = _env(text)
    assert env.get("SHARED_DIR") == "/app/shared"
    assert env.get("PS_DATA_DIR") == "/app/shared/ps_data"


def test_image_has_postgres_18_client_tools():
    """A database switch copies the data with pg_dump/pg_restore/psql (#560),
    which must be Neon's major version (18) or newer."""
    text = DOCKERFILE.read_text()
    assert "postgresql-client-18" in text
