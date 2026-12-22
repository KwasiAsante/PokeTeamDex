"""Switching between Neon and the local Postgres (#559): the write pause,
which database the state file picks, the switch and its failure paths, the
engine swap, and POST /admin/database/switch. No database: migrations and
engines are fakes."""

import asyncio

import httpx
import pytest
from fastapi import FastAPI, HTTPException, Request

import app.database as database
from app.core.config import Settings
from app.core.write_gate import WriteGate
from app.services import db_switch
from app.services.db_state import DatabaseState, active_database_url, load_state, save_state
from app.services.notify import GREEN, RED

NEON = "postgresql+asyncpg://neon/db"
LOCAL = "postgresql+asyncpg://local/db"


def _settings(tmp_path, **kw) -> Settings:
    base = dict(database_url=NEON, local_database_url=LOCAL, secret_key="x",
                db_state_path=str(tmp_path / "state" / "database.json"))
    return Settings(**{**base, **kw})


class FakeNotifier:
    enabled = True

    def __init__(self):
        self.sent = []

    async def send(self, title, description="", *, color=0, fields=None):
        self.sent.append((title, color))


# -- write gate ---------------------------------------------------------------------


def _gated_app(gate: WriteGate, release: asyncio.Event | None = None) -> FastAPI:
    app = FastAPI()

    @app.middleware("http")
    async def gate_mw(request: Request, call_next):
        return await gate.middleware(request, call_next)

    @app.get("/teams")
    async def read():
        return {"ok": True}

    @app.post("/sync/push")
    async def write():
        if release is not None:
            await release.wait()
        return {"ok": True}

    @app.post("/logs/device")
    async def logs():
        return {"ok": True}

    @app.post("/auth/login")
    async def login():
        return {"ok": True}

    return app


def _client(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


@pytest.mark.asyncio
async def test_paused_writes_get_503_and_reads_and_exempt_paths_pass():
    gate = WriteGate()
    async with _client(_gated_app(gate)) as c:
        assert (await c.post("/sync/push")).status_code == 200
        assert await gate.pause(1)
        r = await c.post("/sync/push")
        assert r.status_code == 503
        assert r.headers["retry-after"] == "30"
        assert r.headers["access-control-allow-origin"] == "*"
        assert (await c.get("/teams")).status_code == 200
        assert (await c.post("/logs/device")).status_code == 200
        assert (await c.post("/auth/login")).status_code == 200
        gate.resume()
        assert (await c.post("/sync/push")).status_code == 200


@pytest.mark.asyncio
async def test_pause_waits_for_running_writes():
    gate, release = WriteGate(), asyncio.Event()
    async with _client(_gated_app(gate, release)) as c:
        running = asyncio.create_task(c.post("/sync/push"))
        while gate.in_flight == 0:
            await asyncio.sleep(0.01)
        pausing = asyncio.create_task(gate.pause(5))
        await asyncio.sleep(0.05)
        assert not pausing.done()                         # still waiting for the write
        release.set()
        assert await pausing is True
        assert (await running).status_code == 200
        assert gate.paused


@pytest.mark.asyncio
async def test_pause_gives_up_and_resumes_when_writes_dont_finish():
    gate, release = WriteGate(), asyncio.Event()
    async with _client(_gated_app(gate, release)) as c:
        running = asyncio.create_task(c.post("/sync/push"))
        while gate.in_flight == 0:
            await asyncio.sleep(0.01)
        assert await gate.pause(0.05) is False
        assert not gate.paused
        release.set()
        await running


# -- which database ------------------------------------------------------------------


def test_the_state_file_picks_the_database(tmp_path):
    cfg = _settings(tmp_path)
    assert active_database_url(cfg) == NEON                       # no state file
    save_state(cfg.db_state_path, DatabaseState(active="local"))
    assert active_database_url(cfg) == LOCAL
    assert active_database_url(_settings(tmp_path, local_database_url="")) == NEON   # local unset


# -- the switch -------------------------------------------------------------------------


@pytest.fixture
def fakes(monkeypatch):
    calls = {"copy": [], "migrate": [], "swap": [], "gap": []}
    order = []

    async def copy(src, dst):
        calls["copy"].append((src, dst))
        order.append("copy")
        return "teams|2\nusers|1"

    async def migrate(url):
        calls["migrate"].append(url)
        order.append("migrate")

    async def swap(url):
        calls["swap"].append(url)
        order.append("swap")

    async def no_catalog():
        order.append("catalog")

    async def gap(url):
        calls["gap"].append(url)
        return {"teams": 1_000_001}

    monkeypatch.setattr(db_switch, "open_id_gap_at", gap)
    monkeypatch.setattr(db_switch, "copy_database", copy)
    monkeypatch.setattr(db_switch, "migrate", migrate)
    monkeypatch.setattr(db_switch, "_persist_catalog", no_catalog)
    monkeypatch.setattr(database, "swap_engine", swap)
    monkeypatch.setattr(db_switch, "write_gate", WriteGate())
    calls["order"] = order
    return calls


@pytest.mark.asyncio
async def test_switch_migrates_swaps_saves_and_notifies(tmp_path, fakes):
    cfg, notes = _settings(tmp_path), FakeNotifier()
    msg = await db_switch.switch_database("local", cfg=cfg, notifier=notes)
    assert msg == "switched from neon to local (data copied)"
    assert fakes["copy"] == [(NEON, LOCAL)]                 # from the database being left
    assert fakes["migrate"] == [LOCAL] and fakes["swap"] == [LOCAL]
    await asyncio.sleep(0)                                  # let the catalog task run
    assert fakes["order"] == ["copy", "migrate", "swap", "catalog"]
    state = load_state(cfg.db_state_path)
    assert state.active == "local" and state.switched_at
    assert notes.sent == [("API now on the local database", GREEN)]
    assert not db_switch.write_gate.paused

    assert await db_switch.switch_database("local", cfg=cfg, notifier=notes) == "already on local"
    assert await db_switch.switch_database("neon", cfg=cfg, notifier=notes) == \
        "switched from local to neon (data copied)"
    assert fakes["copy"] == [(NEON, LOCAL), (LOCAL, NEON)]
    assert fakes["swap"] == [LOCAL, NEON]


@pytest.mark.asyncio
async def test_switch_without_copy_skips_it(tmp_path, fakes):
    cfg = _settings(tmp_path)
    msg = await db_switch.switch_database("local", copy=False, cfg=cfg, notifier=FakeNotifier())
    assert msg == "switched from neon to local (no copy); the local data dates from unknown"
    assert fakes["copy"] == [] and fakes["swap"] == [LOCAL]
    assert fakes["gap"] == [LOCAL] and load_state(cfg.db_state_path).id_gap_opened      # #569


@pytest.mark.asyncio
async def test_a_copied_switch_opens_no_id_gap_and_a_failed_gap_does_not_stop_the_switch(tmp_path, fakes, monkeypatch):
    cfg = _settings(tmp_path)
    await db_switch.switch_database("local", cfg=cfg, notifier=FakeNotifier())
    assert fakes["gap"] == [] and not load_state(cfg.db_state_path).id_gap_opened

    async def broken(url):
        raise OSError("refused")

    monkeypatch.setattr(db_switch, "open_id_gap_at", broken)
    cfg = _settings(tmp_path / "other")
    await db_switch.switch_database("local", copy=False, cfg=cfg, notifier=FakeNotifier())
    state = load_state(cfg.db_state_path)
    assert state.active == "local" and not state.id_gap_opened         # the next start retries


@pytest.mark.asyncio
async def test_a_stale_local_copy_needs_force_to_go_back_and_force_clears_it(tmp_path, fakes):
    backups = tmp_path / "dumps"
    backups.mkdir()
    (backups / ".last_success").write_text("1797552000\n")          # 2026-12-18T00:00:00Z
    cfg, notes = _settings(tmp_path, backup_dir=str(backups)), FakeNotifier()
    await db_switch.switch_database("local", copy=False, cfg=cfg, notifier=notes)
    assert load_state(cfg.db_state_path).stale_since == "2026-12-18T00:00:00+00:00"

    with pytest.raises(ValueError, match="force=true"):
        await db_switch.switch_database("neon", cfg=cfg, notifier=notes)
    assert load_state(cfg.db_state_path).active == "local"

    await db_switch.switch_database("neon", force=True, cfg=cfg, notifier=notes)
    state = load_state(cfg.db_state_path)
    assert state.active == "neon" and state.stale_since is None
    assert fakes["copy"] == [(LOCAL, NEON)]


@pytest.mark.asyncio
async def test_a_copied_switch_is_never_stale_and_clears_a_pending_sync_back(tmp_path, fakes):
    cfg = _settings(tmp_path)
    save_state(cfg.db_state_path, DatabaseState(active="local", sync_back_pending=True))
    await db_switch.switch_database("neon", cfg=cfg, notifier=FakeNotifier())
    state = load_state(cfg.db_state_path)
    assert state.stale_since is None and state.sync_back_pending is False


@pytest.mark.asyncio
async def test_notify_false_leaves_the_messages_to_the_caller(tmp_path, fakes, monkeypatch):
    notes = FakeNotifier()
    await db_switch.switch_database("local", cfg=_settings(tmp_path), notifier=notes, notify=False)

    async def migrate(url):
        raise db_switch.SwitchError("boom")

    monkeypatch.setattr(db_switch, "migrate", migrate)
    with pytest.raises(db_switch.SwitchError):
        await db_switch.switch_database("neon", cfg=_settings(tmp_path), notifier=notes, notify=False)
    assert notes.sent == []


@pytest.mark.asyncio
async def test_a_failed_copy_changes_nothing(tmp_path, fakes, monkeypatch):
    from app.services.db_copy import CopyError

    async def copy(src, dst):
        raise CopyError("row counts differ: source=[teams|2] target=[teams|1]")

    async def gap(url):
        calls["gap"].append(url)
        return {"teams": 1_000_001}

    monkeypatch.setattr(db_switch, "open_id_gap_at", gap)
    monkeypatch.setattr(db_switch, "copy_database", copy)
    cfg, notes = _settings(tmp_path), FakeNotifier()
    with pytest.raises(db_switch.SwitchError, match="copying neon to local: row counts differ"):
        await db_switch.switch_database("local", cfg=cfg, notifier=notes)
    assert fakes["migrate"] == [] and fakes["swap"] == []
    assert load_state(cfg.db_state_path).active == "neon"
    assert notes.sent == [("Database switch to local failed", RED)]
    assert not db_switch.write_gate.paused


@pytest.mark.asyncio
@pytest.mark.parametrize("to, kw, message", [
    ("elsewhere", {}, "unknown database"),
    ("local", {"local_database_url": ""}, "LOCAL_DATABASE_URL"),
])
async def test_switch_rejects_bad_targets(tmp_path, fakes, to, kw, message):
    with pytest.raises(ValueError, match=message):
        await db_switch.switch_database(to, cfg=_settings(tmp_path, **kw), notifier=FakeNotifier())
    assert fakes["copy"] == fakes["migrate"] == fakes["swap"] == []


@pytest.mark.asyncio
async def test_a_failed_migration_changes_nothing(tmp_path, fakes, monkeypatch):
    async def migrate(url):
        raise db_switch.SwitchError("migrating the target database failed: boom")

    monkeypatch.setattr(db_switch, "migrate", migrate)
    cfg, notes = _settings(tmp_path), FakeNotifier()
    with pytest.raises(db_switch.SwitchError, match="boom"):
        await db_switch.switch_database("local", cfg=cfg, notifier=notes)
    assert fakes["swap"] == []
    assert load_state(cfg.db_state_path).active == "neon"
    assert notes.sent == [("Database switch to local failed", RED)]
    assert not db_switch.write_gate.paused


@pytest.mark.asyncio
async def test_an_unreachable_target_changes_nothing(tmp_path, fakes, monkeypatch):
    async def swap(url):
        raise OSError("connection refused")

    monkeypatch.setattr(database, "swap_engine", swap)
    cfg = _settings(tmp_path)
    with pytest.raises(db_switch.SwitchError, match="couldn't connect to local"):
        await db_switch.switch_database("local", cfg=cfg, notifier=FakeNotifier())
    assert load_state(cfg.db_state_path).active == "neon"


@pytest.mark.asyncio
async def test_a_state_that_cant_be_saved_switches_back(tmp_path, fakes):
    blocker = tmp_path / "file"
    blocker.write_text("x")                            # a file where the folder should be
    cfg = _settings(tmp_path, db_state_path=str(blocker / "database.json"))
    with pytest.raises(db_switch.SwitchError, match="switched back"):
        await db_switch.switch_database("local", cfg=cfg, notifier=FakeNotifier())
    assert fakes["swap"] == [LOCAL, NEON]


@pytest.mark.asyncio
async def test_writes_still_running_abort_the_switch(tmp_path, fakes, monkeypatch):
    gate = WriteGate()
    gate.in_flight = 1
    gate._idle.clear()
    monkeypatch.setattr(db_switch, "write_gate", gate)
    monkeypatch.setattr(db_switch, "DRAIN_TIMEOUT_S", 0.05)
    with pytest.raises(db_switch.SwitchError, match="still running"):
        await db_switch.switch_database("local", cfg=_settings(tmp_path), notifier=FakeNotifier())
    assert fakes["copy"] == fakes["migrate"] == fakes["swap"] == []


@pytest.mark.asyncio
async def test_migrate_runs_alembic_against_the_target(monkeypatch):
    seen = {}

    class Proc:
        returncode = 1

        async def communicate(self):
            return b"INFO ok\nERROR: relation missing\n", None

    async def fake_exec(*args, cwd, env, **kw):
        seen.update(args=args, cwd=cwd, url=env["ALEMBIC_DATABASE_URL"])
        return Proc()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    with pytest.raises(db_switch.SwitchError, match="relation missing"):
        await db_switch.migrate(LOCAL)
    assert seen["args"][0].endswith("alembic") and seen["args"][1:] == ("upgrade", "head")
    assert (seen["cwd"] / "alembic.ini").exists()
    assert seen["url"] == LOCAL


# -- engine swap ---------------------------------------------------------------------


class FakeEngine:
    def __init__(self, url, fail=False):
        self.url, self.fail, self.disposed = url, fail, False

    def connect(self):
        engine = self

        class Conn:
            async def __aenter__(self):
                if engine.fail:
                    raise OSError("refused")
                return self

            async def __aexit__(self, *exc):
                return False

            async def execute(self, stmt):
                return None

        return Conn()

    async def dispose(self):
        self.disposed = True


@pytest.mark.asyncio
async def test_swap_engine_moves_sessions_and_disposes_the_old_engine(monkeypatch):
    old = FakeEngine(NEON)
    monkeypatch.setattr(database, "engine", old)
    monkeypatch.setattr(database, "make_engine", lambda url: FakeEngine(url))
    bound = {}
    monkeypatch.setattr(database.AsyncSessionLocal, "configure", lambda **kw: bound.update(kw))

    await database.swap_engine(LOCAL)
    assert bound["bind"].url == LOCAL and database.engine is bound["bind"]
    assert old.disposed


@pytest.mark.asyncio
async def test_swap_engine_to_an_unreachable_database_changes_nothing(monkeypatch):
    old, failing = FakeEngine(NEON), FakeEngine(LOCAL, fail=True)
    monkeypatch.setattr(database, "engine", old)
    monkeypatch.setattr(database, "make_engine", lambda url: failing)
    bound = {}
    monkeypatch.setattr(database.AsyncSessionLocal, "configure", lambda **kw: bound.update(kw))

    with pytest.raises(OSError):
        await database.swap_engine(LOCAL)
    assert database.engine is old and bound == {} and failing.disposed and not old.disposed


# -- POST /admin/database/switch ------------------------------------------------------------


@pytest.mark.asyncio
async def test_switch_endpoint(monkeypatch):
    from app.routers import admin

    monkeypatch.setattr(admin.settings, "notify_update_secret", "s3cret")
    seen = []

    async def fake_switch(to, *, copy, force):
        seen.append(copy)
        if to == "local" and copy and force is None:
            raise AssertionError
        if to == "stale":
            raise ValueError("the local data dates from unknown … force=true")
        if to == "bad":
            raise ValueError("unknown database 'bad'")
        if to == "neon":
            raise db_switch.SwitchError("couldn't connect to neon: OSError")
        return f"switched from neon to local ({'data copied' if copy else 'no copy'})"

    monkeypatch.setattr(db_switch, "switch_database", fake_switch)

    async def call(**kw):
        params = dict(x_admin_secret="s3cret", to="local", copy=False, force=True) | kw
        return await admin.switch_database(**params)

    async def status_of(**kw):
        with pytest.raises(HTTPException) as info:
            await call(**kw)
        return info.value.status_code

    assert await status_of(x_admin_secret="wrong") == 401
    assert await status_of(force=False) == 400          # copy=false needs force
    assert await status_of(to="bad") == 400
    assert await status_of(to="neon") == 409
    assert await status_of(to="stale", copy=True, force=False) == 400
    ok = await call()
    assert (ok.message, ok.active) == ("switched from neon to local (no copy)", "local")
    copied = await call(copy=True, force=False)         # the default: copy, no force needed
    assert copied.message == "switched from neon to local (data copied)"
    assert seen[-2:] == [False, True]


@pytest.mark.asyncio
async def test_the_real_app_pauses_writes(monkeypatch):
    from app.core.write_gate import write_gate
    from app.main import app

    assert await write_gate.pause(1)
    try:
        async with _client(app) as c:
            r = await c.post("/sync/push", json={"operations": []})
            assert r.status_code == 503 and r.headers["retry-after"] == "30"
            assert (await c.get("/health")).status_code == 200
    finally:
        write_gate.resume()
