"""Unit tests for export_openapi.py (#403): env, schema checks, and export with a fake interpreter."""

import json
import os
import stat
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from export_openapi import check_schema, export_schema, service_env


def _fake_python(tmp_path: Path, payload: str) -> str:
    """An executable that ignores its arguments and prints ``payload``."""
    script = tmp_path / "fake_python"
    script.write_text(f"#!/bin/sh\ncat <<'JSON'\n{payload}\nJSON\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return str(script)


def test_backend_env_has_dummy_required_settings(tmp_path):
    env = service_env("backend", tmp_path)
    assert env["DATABASE_URL"].startswith("postgresql+asyncpg://")
    assert env["SECRET_KEY"]
    assert env["DEBUG"] == "false"


def test_sprites_env_points_data_dir_at_tmp(tmp_path):
    assert service_env("sprites", tmp_path)["DATA_DIR"] == str(tmp_path / "data")


def test_unknown_service_raises(tmp_path):
    with pytest.raises(ValueError):
        service_env("nope", tmp_path)


def test_check_schema_accepts_valid():
    check_schema({"info": {"title": "PokeTeamDex API"}, "paths": {"/health": {}}}, "backend")


def test_check_schema_rejects_empty_paths():
    with pytest.raises(ValueError):
        check_schema({"info": {"title": "PokeTeamDex API"}, "paths": {}}, "backend")


def test_check_schema_rejects_wrong_title():
    with pytest.raises(ValueError):
        check_schema({"info": {"title": "PokeTeamDex Sprite Service"}, "paths": {"/x": {}}}, "backend")


def test_check_schema_rejects_hosted_server():
    schema = {
        "info": {"title": "PokeTeamDex API"},
        "paths": {"/health": {}},
        "servers": [{"url": "https://poketeamdex.duckdns.org"}],
    }
    with pytest.raises(ValueError):
        check_schema(schema, "backend")


def test_export_schema_writes_checked_file(tmp_path):
    payload = json.dumps({"openapi": "3.1.0", "info": {"title": "PokeTeamDex API"}, "paths": {"/health": {}}})
    out = tmp_path / "out" / "backend.json"
    schema = export_schema("backend", out, python=_fake_python(tmp_path, payload))
    assert schema["info"]["title"] == "PokeTeamDex API"
    assert json.loads(out.read_text())["info"]["title"] == "PokeTeamDex API"


def test_export_schema_fails_on_bad_output(tmp_path):
    out = tmp_path / "backend.json"
    with pytest.raises(ValueError):
        export_schema("backend", out, python=_fake_python(tmp_path, "{}"))
    assert not out.exists()


def test_export_schema_resolves_relative_python_from_callers_cwd(tmp_path, monkeypatch):
    payload = json.dumps({"info": {"title": "PokeTeamDex API"}, "paths": {"/health": {}}})
    _fake_python(tmp_path, payload)
    monkeypatch.chdir(tmp_path)
    schema = export_schema("backend", tmp_path / "b.json", python="./fake_python")
    assert schema["paths"] == {"/health": {}}


def test_main_reports_missing_python_without_traceback(tmp_path, capsys):
    from export_openapi import main

    code = main(["--service", "backend", "--out", str(tmp_path / "b.json"),
                 "--python", str(tmp_path / "no-such-python")])
    assert code == 1
    assert "no-such-python" in capsys.readouterr().err


def test_export_schema_keeps_venv_symlink(tmp_path, monkeypatch):
    # A venv's bin/python is a symlink to the base interpreter; following it
    # would drop the venv's packages. The fake only answers via the link name.
    payload = json.dumps({"info": {"title": "PokeTeamDex API"}, "paths": {"/health": {}}})
    target = tmp_path / "base_python"
    target.write_text(f"#!/bin/sh\ncase \"$0\" in *venv_python) cat <<'JSON'\n{payload}\nJSON\n;; *) echo '{{}}';; esac\n")
    target.chmod(target.stat().st_mode | stat.S_IEXEC)
    (tmp_path / "venv_python").symlink_to(target)
    monkeypatch.chdir(tmp_path)
    schema = export_schema("backend", tmp_path / "b.json", python="./venv_python")
    assert schema["paths"] == {"/health": {}}
