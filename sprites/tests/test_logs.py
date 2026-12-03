"""Logging (#406): the sinks, the request log, the admin events, and the
admin UI's browser logs (POST /admin/logs)."""

from __future__ import annotations

import json
import logging

import httpx
import pytest

from app import logs as logs_mod
from app.admin import backend as backend_mod
from app.config import Settings
from app.logs import BROWSER_LOGGER, FILE_NAME, LokiHandler, setup_logging
from app.main import create_app
from tests.test_ui import PASSWORD, UI, client, flushes, settings, signed_in  # noqa: F401 (fixtures)


def _messages(caplog, name: str | None = None) -> list[str]:
    return [r.getMessage() for r in caplog.records if name is None or r.name == name]


# ── sinks ────────────────────────────────────────────────────────────────────


@pytest.fixture
def restore_root():
    root = logging.getLogger()
    before, level = list(root.handlers), root.level
    yield
    for h in [h for h in root.handlers if h not in before]:
        root.removeHandler(h)
        h.close()
    for h in before:
        if h not in root.handlers:
            root.addHandler(h)
    root.setLevel(level)


def test_setup_writes_a_log_file_and_never_doubles_handlers(tmp_path, restore_root):
    settings = Settings(data_dir=tmp_path)
    setup_logging(settings)
    setup_logging(settings)
    ours = [h for h in logging.getLogger().handlers if getattr(h, "_sprites_log", False)]
    assert len(ours) == 2  # stdout and the file; no LOKI_URL, no Loki
    logging.getLogger("app.test").info("hello file")
    for h in ours:
        h.flush()
    text = (tmp_path / "logs" / FILE_NAME).read_text(encoding="utf-8")
    assert "[INFO ] [app.test] hello file" in text


def test_log_dir_and_loki_are_optional_settings(tmp_path, restore_root, monkeypatch):
    monkeypatch.setattr(logs_mod.LokiHandler, "_worker", lambda self: None)
    setup_logging(Settings(data_dir=tmp_path, log_dir=tmp_path / "elsewhere", loki_url="http://loki:3100"))
    ours = [h for h in logging.getLogger().handlers if getattr(h, "_sprites_log", False)]
    assert any(isinstance(h, LokiHandler) for h in ours)
    assert (tmp_path / "elsewhere").is_dir()


def _record(name: str, level: int, msg: str) -> logging.LogRecord:
    return logging.LogRecord(name, level, __file__, 1, msg, None, None)


def test_loki_streams_split_by_job_and_level(monkeypatch):
    pushed = []
    monkeypatch.setattr(logs_mod, "push", lambda url, streams: pushed.append((url, streams)))
    handler = LokiHandler("http://loki:3100", start=False)
    handler.flush_batch([_record("app.requests", logging.INFO, "GET /v1/x"),
                         _record("app.requests", logging.WARNING, "GET /v1/y → 404"),
                         _record(BROWSER_LOGGER, logging.ERROR, "[ash] TypeError"),
                         _record("app.requests", logging.INFO, "GET /v1/z")])
    url, streams = pushed[0]
    assert url == "http://loki:3100"
    by_labels = {dict(k)["job"] + "/" + dict(k)["level"]: v for k, v in streams.items()}
    assert set(by_labels) == {"server/INFO", "server/WARNING", "admin_ui/ERROR"}
    assert len(by_labels["server/INFO"]) == 2
    assert all(dict(k)["app"] == "poketeamdex_sprites" for k in streams)
    stamps = [ns for v in streams.values() for ns, _ in v]
    assert len(set(stamps)) == 4  # no two lines share a timestamp


def test_loki_push_never_raises():
    logs_mod.push("http://127.0.0.1:9", {(("app", "x"),): [(1, "line")]})  # nothing listens on port 9


# ── request log ──────────────────────────────────────────────────────────────


def test_requests_are_logged_with_status_and_admin(signed_in, caplog):
    caplog.set_level(logging.INFO)
    signed_in.get("/health")
    signed_in.put("/v1/admin/pokemon/giratina-origin/pins/home",
                  json={"source": "nope", "path": "missing.png"}, headers=UI)
    signed_in.get("/v1/pokemon/not-a-pokemon/resolved")
    lines = _messages(caplog, "app.requests")
    assert not any("/health" in m for m in lines)
    assert any(m.startswith("PUT /v1/admin/pokemon/giratina-origin/pins/home → 422") and
               m.endswith("by ash@example.test") for m in lines)
    assert any(m.startswith("GET /v1/pokemon/not-a-pokemon/resolved → 404") for m in lines)
    levels = {r.getMessage().split(" →")[0]: r.levelname for r in caplog.records if r.name == "app.requests"}
    assert levels["PUT /v1/admin/pokemon/giratina-origin/pins/home"] == "WARNING"


def test_admin_api_with_the_secret_is_logged_as_secret(settings, caplog):
    caplog.set_level(logging.INFO)
    from fastapi.testclient import TestClient
    c = TestClient(create_app(settings.model_copy(update={"admin_secret": "s3"})))
    c.get("/v1/admin/preferences", headers={"X-Admin-Secret": "s3"})
    c.get("/v1/admin/preferences", headers={"X-Admin-Secret": "wrong"})
    lines = _messages(caplog, "app.requests")
    assert any(m.startswith("GET /v1/admin/preferences → 200") and m.endswith("by secret") for m in lines)
    assert any(m.startswith("GET /v1/admin/preferences → 401") for m in lines)


def test_image_hits_are_only_logged_when_they_fail(client, settings, caplog):
    caplog.set_level(logging.INFO)
    (settings.files_dir / "a").mkdir(parents=True, exist_ok=True)
    (settings.files_dir / "a" / "b.png").write_bytes(b"png")
    client.get("/files/a/b.png")
    client.get("/admin/static/admin.js")
    client.get("/files/a/missing.png")
    lines = _messages(caplog, "app.requests")
    assert lines == [next(m for m in lines if m.startswith("GET /files/a/missing.png → 404"))]


def test_an_unhandled_error_is_logged_with_its_traceback(settings, caplog):
    caplog.set_level(logging.INFO)
    from fastapi.testclient import TestClient
    app = create_app(settings)

    @app.get("/boom")
    def boom():
        raise RuntimeError("kaboom")

    r = TestClient(app, raise_server_exceptions=False).get("/boom")
    assert r.status_code == 500
    rec = next(r for r in caplog.records if r.name == "app.requests" and "/boom" in r.getMessage())
    assert rec.levelname == "ERROR" and rec.exc_info and "kaboom" in str(rec.exc_info[1])


# ── admin events ─────────────────────────────────────────────────────────────


def test_sign_in_and_out_are_logged_without_the_password(client, caplog):
    caplog.set_level(logging.INFO)
    client.post("/admin/login", data={"email": "ash@example.test", "password": "wrong-one"})
    client.post("/admin/login", data={"email": "ash@example.test", "password": PASSWORD})
    client.post("/admin/logout")
    lines = _messages(caplog, "app.ui.routes")
    assert lines == ["admin UI sign-in refused for ash@example.test: Wrong email or password.",
                     "admin UI sign-in: ash@example.test", "admin UI sign-out: ash@example.test"]
    assert not any(PASSWORD in m or "wrong-one" in m for m in _messages(caplog))


def test_cache_flushes_are_logged(settings, caplog):
    caplog.set_level(logging.INFO)
    s = settings.model_copy(update={"backend_admin_secret": "x"})
    ok = httpx.MockTransport(lambda r: httpx.Response(200, json={"deleted": 3}))
    down = httpx.MockTransport(lambda r: httpx.Response(502))
    backend_mod.flush(s, [25], transport=ok)
    backend_mod.flush(s, None, transport=down)
    recs = [r for r in caplog.records if r.name == "app.admin.backend"]
    assert [(r.levelname, r.getMessage()) for r in recs] == [
        ("INFO", "backend cache flush (Pokémon [25]): ok (3 cached rows evicted)"),
        ("WARNING", "backend cache flush (everything): failed: HTTP 502")]


def test_import_jobs_are_logged(client, caplog, monkeypatch):
    from app.admin import jobs as jobs_mod
    from app.importers.run import RunResult

    def fake_run(settings, names, *, force, log, trigger):
        log("pokeapi: up to date")
        return RunResult(up_to_date=names)

    monkeypatch.setattr(jobs_mod, "run_imports", fake_run)
    caplog.set_level(logging.INFO)
    jobs = client.app.state.import_jobs
    jobs.start(["pokeapi"])
    jobs.wait()
    lines = _messages(caplog, "app.admin.jobs")
    assert lines[0] == "import started: pokeapi"
    assert "import pokeapi: pokeapi: up to date" in lines
    assert lines[-1].startswith("import done: imported none, up to date ['pokeapi']")


# ── admin UI browser logs ────────────────────────────────────────────────────


def test_browser_logs_need_a_ui_session(client, signed_in):
    assert client.post("/admin/logs", json=["x"]).status_code == 401  # no UI header
    signed_in.post("/admin/logout")
    assert signed_in.post("/admin/logs", json=["x"], headers=UI).status_code == 401


def test_browser_logs_are_logged_as_admin_ui(signed_in, caplog):
    caplog.set_level(logging.INFO)
    r = signed_in.post("/admin/logs", json=["/admin/pins error: boom"], headers={**UI, "X-Level": "warning"})
    assert r.status_code == 200 and r.json() == {"message": "ok"}
    recs = [r for r in caplog.records if r.name == BROWSER_LOGGER]
    assert [(r.levelname, r.getMessage()) for r in recs] == [
        ("WARNING", "[ash@example.test] /admin/pins error: boom")]
    assert not any("/admin/logs" in m for m in _messages(caplog, "app.requests"))  # the post itself is quiet


@pytest.mark.parametrize("body", ["not json", json.dumps({"a": 1}), json.dumps(["ok", 3])])
def test_browser_logs_reject_other_bodies(signed_in, body):
    r = signed_in.post("/admin/logs", content=body, headers={**UI, "Content-Type": "application/json"})
    assert r.status_code == 400


def test_browser_logs_are_capped(signed_in, caplog):
    caplog.set_level(logging.INFO)
    signed_in.post("/admin/logs", json=["x" * 5000] * 60, headers=UI)
    recs = [r.getMessage() for r in caplog.records if r.name == BROWSER_LOGGER]
    assert len(recs) == 51 and recs[-1] == "[ash@example.test] 10 more lines dropped"
    assert len(recs[0]) == len("[ash@example.test] ") + 2000


# ── command-line tools ───────────────────────────────────────────────────────


def _cli_log(tmp_path) -> str:
    for h in logging.getLogger().handlers:
        h.flush()
    return (tmp_path / "logs" / logs_mod.CLI_FILE_NAME).read_text(encoding="utf-8")


@pytest.fixture
def cli_env(tmp_path, monkeypatch, restore_root):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.delenv("LOKI_URL", raising=False)
    return tmp_path


def test_a_cli_run_logs_to_its_own_file_and_keeps_the_terminal(cli_env, capsys):
    from app.cli import echo, run_cli

    def main(argv, settings):
        echo("imported pokeapi")
        echo("warning: slow", err=True)
        print("read-only report line")
        return 0

    assert run_cli("python -m app.fake", main, ["import", "pokeapi"]) == 0
    out = capsys.readouterr()
    assert out.out == "imported pokeapi\nread-only report line\n"  # no JSON log lines in the terminal
    assert out.err == "warning: slow\n"
    text = _cli_log(cli_env)
    assert "[INFO ] [app.cli] python -m app.fake import pokeapi: started" in text
    assert "[INFO ] [app.cli] imported pokeapi" in text
    assert "[WARNING] [app.cli] warning: slow" in text
    assert "read-only report line" not in text
    assert "python -m app.fake import pokeapi: exit 0 after" in text
    assert not (cli_env / "logs" / FILE_NAME).exists()  # the service's file is left alone


def test_a_cli_crash_or_usage_error_is_logged_and_still_raised(cli_env):
    from app.cli import run_cli

    def crash(argv, settings):
        raise RuntimeError("disk on fire")

    def usage(argv, settings):
        raise SystemExit(2)

    with pytest.raises(RuntimeError):
        run_cli("python -m app.fake", crash, ["build"])
    with pytest.raises(SystemExit):
        run_cli("python -m app.fake", usage, ["--bogus"])
    text = _cli_log(cli_env)
    assert "[ERROR] [app.cli] python -m app.fake build: crashed after" in text and "disk on fire" in text
    assert "[WARNING] [app.cli] python -m app.fake --bogus: usage error" in text


def test_real_cli_errors_are_logged(cli_env, capsys):
    from app.cli import run_cli
    from app.lookup.__main__ import main as lookup_main

    assert run_cli("python -m app.lookup", lookup_main, ["resolve", "pikachu"]) == 1
    assert "error: no index" in capsys.readouterr().err
    text = _cli_log(cli_env)
    assert "[ERROR] [app.cli] error: no index at" in text
    assert "python -m app.lookup resolve pikachu: exit 1 after" in text


def test_cli_loki_lines_are_job_cli():
    handler = LokiHandler("http://loki:3100", job="cli", start=False)
    streams = handler.streams([_record("app.cli", logging.INFO, "started")])
    assert [dict(k)["job"] for k in streams] == ["cli"]


def test_closing_the_loki_handler_sends_what_is_queued(monkeypatch):
    pushed = []
    monkeypatch.setattr(logs_mod, "push", lambda url, streams: pushed.append(streams))
    handler = LokiHandler("http://loki:3100", job="cli")
    for i in range(25):
        handler.emit(_record("app.cli", logging.INFO, f"line {i}"))
    handler.close()  # well before the 3 s flush interval
    lines = [line for streams in pushed for values in streams.values() for _, line in values]
    assert len(lines) == 25 and lines[-1].endswith("line 24")
    handler.close()  # a second close (logging's atexit hook) is harmless
