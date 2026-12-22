"""Copying the data before a switch (#560): URL conversion, the commands
run (no password on the command line), the row-count check, and that the
cache tables match the backup runner's. Commands are faked; a real run is
in the PR's end-to-end check."""

import asyncio
import re
from pathlib import Path

import pytest

from app.services import db_copy
from app.services.db_copy import CACHE_TABLES, COUNT_SQL, CopyError, copy_database, libpq

BACKUP_SH = Path(__file__).resolve().parents[1] / "backup" / "backup.sh"


@pytest.mark.parametrize("url, expected_url, password", [
    ("postgresql+asyncpg://neondb_owner:p%40ss@ep-x.neon.tech/neondb?ssl=require",
     "postgresql://neondb_owner@ep-x.neon.tech/neondb?sslmode=require", "p@ss"),
    ("postgresql+asyncpg://backup:secret@backup-db:5432/poketeamdex",
     "postgresql://backup@backup-db:5432/poketeamdex", "secret"),
    ("postgresql+asyncpg://dev@localhost/db", "postgresql://dev@localhost/db", ""),
])
def test_libpq_form(url, expected_url, password):
    conn = libpq(url)
    assert (conn.url, conn.password) == (expected_url, password)
    assert conn.env().get("PGPASSWORD", "") == password


def test_cache_tables_match_the_backup_runner():
    match = re.search(r'^CACHE_TABLES="([^"]*)"', BACKUP_SH.read_text(), flags=re.M)
    assert match and tuple(match.group(1).split()) == CACHE_TABLES
    for table in CACHE_TABLES:
        assert f"'{table}'" in COUNT_SQL


class FakeProc:
    def __init__(self, out: str = "", code: int = 0):
        self.out, self.returncode = out, code

    async def communicate(self):
        return self.out.encode(), None

    def kill(self):
        pass


def _fake_exec(monkeypatch, answer):
    """Record each command (and its PGPASSWORD); answer(args) → FakeProc."""
    calls = []

    async def fake(*args, env, **kw):
        calls.append((args, env.get("PGPASSWORD")))
        return answer(args)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake)
    return calls


SRC = "postgresql+asyncpg://neondb_owner:srcpw@ep-x.neon.tech/neondb?ssl=require"
DST = "postgresql+asyncpg://backup:dstpw@backup-db:5432/poketeamdex"


@pytest.mark.asyncio
async def test_copy_dumps_restores_and_checks(monkeypatch):
    calls = _fake_exec(monkeypatch, lambda args: FakeProc("teams|2\nusers|1\n" if args[0] == "psql" and "-At" in args else ""))
    counts = await copy_database(SRC, DST)
    assert counts == "teams|2\nusers|1"
    tools = [args[0] for args, _ in calls]
    assert tools == ["pg_dump", "psql", "pg_restore", "psql", "psql"]
    dump_args, dump_pw = calls[0]
    assert "--exclude-table-data=public.pokemon_resolved" in dump_args
    assert "--exclude-table-data=public.catalog_cache" in dump_args
    assert dump_pw == "srcpw" and calls[2][1] == "dstpw"
    assert "DROP SCHEMA IF EXISTS public CASCADE;" in calls[1][0]
    for args, _ in calls:                                # never a password on the command line
        assert not any("srcpw" in a or "dstpw" in a for a in args)


@pytest.mark.asyncio
async def test_different_counts_fail(monkeypatch):
    def answer(args):
        if args[0] == "psql" and "-At" in args:
            return FakeProc("teams|2\n" if "ep-x.neon.tech" in " ".join(args) else "teams|1\n")
        return FakeProc()

    _fake_exec(monkeypatch, answer)
    with pytest.raises(CopyError, match=r"row counts differ: source=\[teams\|2\] target=\[teams\|1\]"):
        await copy_database(SRC, DST)


@pytest.mark.asyncio
async def test_a_failing_tool_reports_its_last_line(monkeypatch):
    _fake_exec(monkeypatch, lambda args: FakeProc("pg_dump: error: connection refused\n", code=1)
               if args[0] == "pg_dump" else FakeProc())
    with pytest.raises(CopyError, match="dump failed: pg_dump: error: connection refused"):
        await copy_database(SRC, DST)


@pytest.mark.asyncio
async def test_persist_loaded_skips_an_unloaded_catalog():
    from app.services.catalog_service import CatalogService

    svc = CatalogService()
    assert await svc.persist_loaded() is False
