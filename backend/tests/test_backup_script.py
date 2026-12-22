"""backend/backup/backup.sh follows the API's active database (#562). Runs the
real script with stub pg_dump / pg_restore / psql that record their calls:
on Neon it dumps Neon and restores into backup-db; while the API runs on
backup-db it only dumps backup-db and never touches Neon."""

import os
import subprocess
from pathlib import Path

import pytest

BACKUP_SH = Path(__file__).resolve().parents[1] / "backup" / "backup.sh"
NEON = "postgresql://neon.example/db?sslmode=require"
LOCAL = "postgresql://backup:pw@backup-db:5432/poketeamdex"

STUB = """#!/bin/sh
echo "$(basename "$0") $*" >> "$CALLS"
case "$(basename "$0")" in
  pg_dump)
    while [ $# -gt 0 ]; do [ "$1" = -f ] && out="$2"; shift; done
    echo dump > "$out"
    [ -n "${FLIP_STATE:-}" ] && printf '{"active": "local"}' > "$STATE_FILE"
    ;;
  psql)
    case "$*" in *"SELECT table_name"*) echo "teams|2"; echo "users|1";; esac
    ;;
esac
exit 0
"""


@pytest.fixture
def env(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in ("pg_dump", "pg_restore", "psql"):
        (bin_dir / tool).write_text(STUB)
        (bin_dir / tool).chmod(0o755)
    (tmp_path / "dumps").mkdir()
    (tmp_path / "state").mkdir()
    return {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "CALLS": str(tmp_path / "calls"),
        "SOURCE_URL": NEON,
        "BACKUP_DB_PASSWORD": "pw",
        "LOCAL_URL": LOCAL,
        "BACKUP_DIR": str(tmp_path / "dumps"),
        "STATE_FILE": str(tmp_path / "state" / "database.json"),
        "RETRY_DELAY_S": "0",
        "KEEP_DUMPS": "2",
    }


def _run(env) -> tuple[int, str, list[str]]:
    proc = subprocess.run(["sh", str(BACKUP_SH), "--once"], env=env, capture_output=True, text=True, timeout=60)
    calls = Path(env["CALLS"]).read_text().splitlines() if Path(env["CALLS"]).exists() else []
    return proc.returncode, proc.stdout + proc.stderr, calls


def _state(env, text: str) -> None:
    Path(env["STATE_FILE"]).write_text(text)


def _dumps(env) -> list[Path]:
    return sorted(Path(env["BACKUP_DIR"]).glob("poketeamdex-*.dump"))


@pytest.mark.parametrize("state", [None, '{\n  "active": "neon"\n}'])
def test_on_neon_it_dumps_neon_and_restores_into_backup_db(env, state):
    if state is not None:
        _state(env, state)
    code, out, calls = _run(env)
    assert code == 0, out
    assert "mode=neon" in out and "backup succeeded mode=neon" in out
    assert calls[0].startswith("pg_dump") and NEON in calls[0]
    assert any("DROP SCHEMA" in c and LOCAL in c for c in calls)
    assert any(c.startswith("pg_restore --no-owner") and LOCAL in c for c in calls)
    assert len(_dumps(env)) == 1 and (Path(env["BACKUP_DIR"]) / ".last_success").exists()
    started = int((Path(env["BACKUP_DIR"]) / ".last_copy_started").read_text())        # #569
    assert started <= int((Path(env["BACKUP_DIR"]) / ".last_success").read_text())


@pytest.mark.parametrize("state", [
    '{\n  "active": "local",\n  "switched_at": "2026-12-20T00:00:00+00:00"\n}',   # as the API writes it
    '{"active": "local"}',                                                        # by hand, one line
])
def test_on_local_it_only_dumps_backup_db_and_never_touches_neon(env, state):
    _state(env, state)
    code, out, calls = _run(env)
    assert code == 0, out
    assert "backup succeeded mode=local" in out
    assert not any(NEON in c for c in calls)
    assert not any("DROP SCHEMA" in c for c in calls)
    assert not any(c.startswith("pg_restore --no-owner") for c in calls)
    assert calls[0].startswith("pg_dump") and LOCAL in calls[0]
    assert "--exclude-table-data=public.pokemon_resolved" in calls[0]
    assert any(c.startswith("pg_restore -l") for c in calls)            # the dump reads back
    assert len(_dumps(env)) == 1 and (Path(env["BACKUP_DIR"]) / ".last_success").exists()
    assert not (Path(env["BACKUP_DIR"]) / ".last_copy_started").exists()   # backup-db wasn't restored


def test_local_dumps_are_rotated(env):
    _state(env, '{"active": "local"}')
    for day, name in enumerate(("poketeamdex-20261201T080000Z.dump", "poketeamdex-20261202T080000Z.dump")):
        (Path(env["BACKUP_DIR"]) / name).write_text("old")
        mtime = 1_700_000_000 + day * 86_400
        os.utime(Path(env["BACKUP_DIR"]) / name, (mtime, mtime))
    code, out, _ = _run(env)
    assert code == 0, out
    dumps = _dumps(env)
    assert len(dumps) == 2 and "20261201" not in " ".join(p.name for p in dumps)


def test_a_switch_during_the_run_keeps_the_dump_and_skips_the_restore(env):
    env["FLIP_STATE"] = "1"                                  # the API switches while pg_dump runs
    code, out, calls = _run(env)
    assert code == 0, out
    assert "not restoring" in out
    assert not any("DROP SCHEMA" in c for c in calls)
    assert not any(c.startswith("pg_restore") for c in calls)
    assert len(_dumps(env)) == 1


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any file")
def test_an_unreadable_state_file_fails_the_run_without_touching_anything(env):
    _state(env, '{"active": "local"}')
    Path(env["STATE_FILE"]).chmod(0)
    try:
        code, out, calls = _run(env)
    finally:
        Path(env["STATE_FILE"]).chmod(0o600)
    assert code == 1 and "can't read the API's state file" in out
    assert calls == []


def test_the_compose_file_mounts_the_api_state_read_only():
    compose = (BACKUP_SH.parent / "docker-compose.yml").read_text()
    assert "${API_STATE_DIR:-../state}:/state:ro" in compose
