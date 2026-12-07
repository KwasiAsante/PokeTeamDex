"""Unit tests for check_docs_site.py (#403): absolute links, secrets, and the built reference."""

import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from check_docs_site import check_built_site, find_absolute_links, find_secrets


def test_finds_markdown_absolute_link_only():
    assert find_absolute_links("[a](/x) [b](x.md) [c](https://e.com) [d](//cdn.x/y)") == ["/x"]


def test_finds_html_absolute_href_and_src():
    md = '<a href="/docs/">x</a> <img src="/logo.png"> <a href="../ok/">y</a>'
    assert find_absolute_links(md) == ["/docs/", "/logo.png"]


def test_finds_discord_webhook():
    assert find_secrets("hook: https://discord.com/api/webhooks/123456/abcDEF")


def test_finds_github_token():
    assert find_secrets("token ghp_" + "a" * 36)


def test_finds_real_database_password():
    assert find_secrets("postgresql://u:hunter2@h/db")
    assert find_secrets("postgresql+asyncpg://user:s3cr3t@ep-x.neon.tech/neondb?ssl=require")


def test_finds_ip_address():
    assert find_secrets("server at 10.0.0.5")


def test_allows_placeholders_and_local_addresses():
    text = (
        "postgresql://<user>:<password>@<host>/db\n"
        "postgresql+asyncpg://user:password@host/db\n"
        "postgresql+asyncpg://postgres:postgres@db:5432/poketeamdex\n"
        "postgresql://…:…@ep-….neon.tech/neondb\n"
        "http://127.0.0.1:8000 and 0.0.0.0:8010\n"
    )
    assert find_secrets(text) == []


def _site(tmp_path: Path, *, sprites_json: bool = True) -> Path:
    ref = tmp_path / "reference"
    for svc in ("backend", "sprites"):
        (ref / svc).mkdir(parents=True)
        (ref / svc / "index.html").write_text(f"<script>Redoc.init('../{svc}.json')</script>")
        if svc == "backend" or sprites_json:
            (ref / f"{svc}.json").write_text("{}")
    return tmp_path


def test_built_site_missing_schema_is_reported(tmp_path):
    problems = check_built_site(_site(tmp_path, sprites_json=False))
    assert any("sprites.json" in p for p in problems)


def test_built_site_page_not_loading_parent_json_is_reported(tmp_path):
    site = _site(tmp_path)
    (site / "reference" / "backend" / "index.html").write_text("<script>Redoc.init('backend.json')</script>")
    assert any("../backend.json" in p for p in check_built_site(site))


def test_complete_built_site_has_no_problems(tmp_path):
    assert check_built_site(_site(tmp_path)) == []


def test_allows_android_emulator_host_alias():
    # The emulator's fixed alias for the host machine, shown in the app's Settings.
    assert find_secrets("Android emulator: http://10.0.2.2:8000") == []


def test_allows_local_dev_compose_credentials():
    # backend/docker-compose.yml's throwaway dev database, committed in the repo.
    assert find_secrets("postgresql+asyncpg://dev:dev@db:5432/poketeamdex") == []


def test_built_site_secret_in_schema_is_reported(tmp_path):
    site = _site(tmp_path)
    (site / "reference" / "backend.json").write_text('{"description": "hook https://discord.com/api/webhooks/1/x"}')
    assert any("backend.json" in p and "secret" in p for p in check_built_site(site))
