"""Copying the data from one database to the other before a switch (#560,
design: docs/investigation/556-neon-quota-failover.md §3.3).

The same dump the backup runner makes (``backend/backup/backup.sh``): the
``public`` schema, cache tables as schema only (the API refills them, and
their data is most of the database), restored into a fresh ``public`` on the
target, then an exact per-table row-count check (cache tables skipped).
Runs the Postgres 18 client tools in the image; passwords go through
``PGPASSWORD``, never the command line, and no URL appears in an error.
"""

from __future__ import annotations

import asyncio
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit

# Keep in step with CACHE_TABLES in backend/backup/backup.sh (a test checks).
CACHE_TABLES = ("pokemon_resolved", "catalog_cache")

STEP_TIMEOUT_S = 300

_cache_list = ", ".join(f"'{t}'" for t in CACHE_TABLES)
COUNT_SQL = (
    "SELECT table_name, (xpath('/row/c/text()', query_to_xml(format('SELECT count(*) AS c FROM public.%I', "
    "table_name), false, true, '')))[1]::text::int FROM information_schema.tables WHERE table_schema='public' "
    f"AND table_type='BASE TABLE' AND table_name NOT IN ({_cache_list}) ORDER BY 1;"
)


class CopyError(Exception):
    """A copy step failed; the target may be part-written but isn't in use."""


@dataclass
class Conn:
    """libpq form of an asyncpg URL: a password-free URL plus the password."""
    url: str
    password: str

    def env(self) -> dict[str, str]:
        env = dict(os.environ)
        env.pop("PGPASSWORD", None)
        if self.password:
            env["PGPASSWORD"] = self.password
        return env


def libpq(url: str) -> Conn:
    """``postgresql+asyncpg://u:p@h/db?ssl=require`` → ``postgresql://u@h/db?sslmode=require``
    (the CLI tools take ``sslmode``; asyncpg takes ``ssl``)."""
    parts = urlsplit(url)
    scheme = "postgresql"
    password = unquote(parts.password) if parts.password else ""
    netloc = parts.hostname or ""
    if parts.username:
        netloc = f"{parts.username}@{netloc}"
    if parts.port:
        netloc = f"{netloc}:{parts.port}"
    query = [("sslmode", v) if k == "ssl" else (k, v) for k, v in parse_qsl(parts.query)]
    return Conn(urlunsplit((scheme, netloc, parts.path, urlencode(query), "")), password)


async def _run(step: str, args: list[str], conn: Conn) -> str:
    proc = await asyncio.create_subprocess_exec(
        *args, env=conn.env(),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), STEP_TIMEOUT_S)
    except asyncio.TimeoutError:
        proc.kill()
        raise CopyError(f"{step} took over {STEP_TIMEOUT_S} s")
    text = out.decode(errors="replace")
    if proc.returncode != 0:
        last = [line for line in text.strip().splitlines() if line.strip()][-1:] or ["no output"]
        raise CopyError(f"{step} failed: {last[0][:300]}")
    return text


async def dump(src: Conn, path: Path) -> None:
    excludes = [f"--exclude-table-data=public.{t}" for t in CACHE_TABLES]
    await _run("dump", ["pg_dump", "-Fc", "-n", "public", "--no-owner", "--no-acl",
                        *excludes, "-d", src.url, "-f", str(path)], src)


async def restore(dst: Conn, path: Path) -> None:
    """Replace the target's ``public`` schema with the dump's."""
    await _run("clearing the target", ["psql", "-q", "-v", "ON_ERROR_STOP=1", "-d", dst.url,
                                       "-c", "DROP SCHEMA IF EXISTS public CASCADE;"], dst)
    await _run("restore", ["pg_restore", "--no-owner", "--no-acl", "--exit-on-error",
                           "-d", dst.url, str(path)], dst)


async def row_counts(conn: Conn) -> str:
    return await _run("counting rows", ["psql", "-At", "-v", "ON_ERROR_STOP=1", "-d", conn.url,
                                        "-c", COUNT_SQL], conn)


async def copy_database(src_url: str, dst_url: str) -> str:
    """Copy ``src_url``'s data over ``dst_url``'s and check the row counts.
    Returns the counts (``table|rows`` lines). Raises CopyError."""
    src, dst = libpq(src_url), libpq(dst_url)
    with tempfile.TemporaryDirectory(prefix="db-copy-") as tmp:
        path = Path(tmp) / "copy.dump"
        await dump(src, path)
        await restore(dst, path)
    before, after = await row_counts(src), await row_counts(dst)
    if not before.strip() or before != after:
        flat = lambda s: " ".join(s.split())  # noqa: E731
        raise CopyError(f"row counts differ: source=[{flat(before)}] target=[{flat(after)}]")
    return before.strip()
