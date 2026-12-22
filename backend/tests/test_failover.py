"""Automatic failover (#561): spotting Neon's quota error, the emergency move
to the local copy (requests, startup), how old that copy is, and the
monitor's switch at 90% and back after the reset. No database, no network:
switches, Neon and Discord are fakes."""

import asyncio
import os
from datetime import datetime, timezone

import httpx
import pytest
from sqlalchemy.exc import DBAPIError

from app.core.config import Settings
from app.services import db_switch, failover
from app.services.db_state import DatabaseState, last_backup_time, load_state, save_state
from app.services.neon_monitor import NeonMonitor, NeonUsage
from app.services.notify import GREEN, RED

GB = 1_000_000_000
NEON = "postgresql+asyncpg://neon/db"
LOCAL = "postgresql+asyncpg://local/db"
QUOTA = "ERROR:  Your account or project has exceeded the quota. Upgrade your plan to increase limits."


def _settings(tmp_path, **kw) -> Settings:
    base = dict(database_url=NEON, local_database_url=LOCAL, secret_key="x",
                neon_api_key="key", neon_project_id="proj-1",
                db_state_path=str(tmp_path / "state" / "database.json"))
    return Settings(**{**base, **kw})


class FakeNotifier:
    enabled = True

    def __init__(self):
        self.sent = []

    async def send(self, title, description="", *, color=0, fields=None):
        self.sent.append((title, description, color))


@pytest.fixture(autouse=True)
def _fresh_failover(monkeypatch):
    monkeypatch.setattr(failover, "_task", None)
    monkeypatch.setattr(failover, "_last_failure", None)


@pytest.fixture
def switches(monkeypatch):
    """A fake switch_database that records its calls and moves the state;
    set ``switches.fail`` to an exception to make the next calls fail."""

    class Switches(list):
        fail: Exception | None = None

    calls = Switches()

    async def fake(to, *, copy=True, force=False, cfg, notifier=None, notify=True):
        calls.append({"to": to, "copy": copy, "force": force, "notify": notify})
        if calls.fail is not None:
            raise calls.fail
        state = load_state(cfg.db_state_path)
        state.active = to
        state.sync_back_pending = False
        state.stale_since = None if (copy or to == "neon") else (last_backup_time(cfg.backup_dir) or "unknown")
        save_state(cfg.db_state_path, state)
        return f"switched to {to}"

    monkeypatch.setattr(db_switch, "switch_database", fake)
    return calls


# -- the quota error ---------------------------------------------------------------------


def test_quota_errors_are_spotted_however_they_are_wrapped():
    assert failover.is_quota_error(QUOTA)
    assert failover.is_quota_error("Your project has exceeded the data transfer quota.")
    wrapped = DBAPIError("SELECT 1", {}, Exception(QUOTA))
    assert failover.is_quota_error(wrapped)
    try:
        try:
            raise OSError(QUOTA)
        except OSError as inner:
            raise RuntimeError("couldn't store _categories") from inner
    except RuntimeError as outer:
        assert failover.is_quota_error(outer)
    assert not failover.is_quota_error(OSError("connection refused"))
    assert not failover.is_quota_error(None)


# -- how old the local copy is ------------------------------------------------------------


def test_last_backup_time(tmp_path):
    assert last_backup_time("") is None
    assert last_backup_time(str(tmp_path)) is None                  # nothing there
    old, new = tmp_path / "poketeamdex-a.dump", tmp_path / "poketeamdex-b.dump"
    old.write_text("x")
    new.write_text("x")
    os.utime(old, (1797465600, 1797465600))
    os.utime(new, (1797552000, 1797552000))                          # 2026-12-18T00:00Z
    assert last_backup_time(str(tmp_path)) == "2026-12-18T00:00:00+00:00"
    (tmp_path / ".last_success").write_text("1797555600\n")         # wins over the dumps
    assert last_backup_time(str(tmp_path)) == "2026-12-18T01:00:00+00:00"


# -- emergency switch (running API) ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_emergency_moves_to_the_local_copy_without_copying_and_alerts(tmp_path, switches):
    (tmp_path / ".last_success").write_text("1797552000")
    cfg, notes = _settings(tmp_path, backup_dir=str(tmp_path)), FakeNotifier()
    assert await failover.emergency_switch(cfg, notes)
    assert switches == [{"to": "local", "copy": False, "force": True, "notify": False}]
    assert load_state(cfg.db_state_path).stale_since == "2026-12-18T00:00:00+00:00"
    [(title, description, color)] = notes.sent
    assert color == RED and "backup copy" in title
    assert "2026-12-18T00:00:00+00:00" in description and "database/reconcile" in description


@pytest.mark.asyncio
@pytest.mark.parametrize("kw, state", [
    ({"db_auto_switch": False}, "neon"),
    ({"local_database_url": ""}, "neon"),
    ({}, "local"),
])
async def test_emergency_does_nothing_when_off_unconfigured_or_already_local(tmp_path, switches, kw, state):
    cfg = _settings(tmp_path, **kw)
    save_state(cfg.db_state_path, DatabaseState(active=state))
    await failover.emergency_switch(cfg, FakeNotifier())
    assert switches == []


@pytest.mark.asyncio
async def test_a_failed_emergency_alerts_and_waits_before_trying_again(tmp_path, switches, monkeypatch):
    switches.fail = db_switch.SwitchError("couldn't connect to local: OSError")
    cfg, notes = _settings(tmp_path), FakeNotifier()
    monkeypatch.setattr(failover, "settings", cfg)
    assert not await failover.emergency_switch(cfg, notes)
    assert notes.sent[0][2] == RED and "failed" in notes.sent[0][0]
    assert failover.report_quota_error(Exception(QUOTA), cfg)        # still a 503 …
    assert failover._task is None                                     # … but no new attempt yet


@pytest.mark.asyncio
async def test_report_starts_one_emergency_switch(tmp_path, switches, monkeypatch):
    monkeypatch.setattr(failover.time, "monotonic", lambda: 5.0)     # a host booted 5 s ago
    cfg = _settings(tmp_path)
    assert not failover.report_quota_error(OSError("connection refused"), cfg)
    assert failover._task is None
    assert failover.report_quota_error(Exception(QUOTA), cfg)
    first = failover._task
    assert failover.report_quota_error(Exception(QUOTA), cfg)
    assert failover._task is first
    await first
    assert [c["to"] for c in switches] == ["local"]


@pytest.mark.asyncio
async def test_a_request_hitting_the_quota_gets_503_and_starts_the_switch(monkeypatch):
    from app.database import get_db
    from app.main import app

    started = []
    monkeypatch.setattr("app.main.report_quota_error",
                        lambda exc: started.append(exc) or failover.is_quota_error(exc))

    async def over_quota():
        raise DBAPIError("connect", {}, Exception(QUOTA))
        yield  # pragma: no cover

    app.dependency_overrides[get_db] = over_quota
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            r = await c.post("/auth/login", json={"email": "a@b.c", "password": "x"})
    finally:
        app.dependency_overrides.pop(get_db)
    assert r.status_code == 503 and r.headers["retry-after"] == "30"
    assert len(started) == 1


# -- startup -------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_startup_moves_to_the_local_copy_when_neon_is_over_quota(tmp_path, monkeypatch):
    async def neon_error(url):
        assert url == NEON
        return DBAPIError("connect", {}, Exception(QUOTA))

    monkeypatch.setattr(failover, "_neon_error", neon_error)
    cfg, notes = _settings(tmp_path), FakeNotifier()
    assert "moved to the local copy from unknown" in await failover.startup_check(cfg, notes)
    state = load_state(cfg.db_state_path)
    assert state.active == "local" and state.stale_since == "unknown" and state.switched_at
    assert notes.sent[0][2] == RED and "unknown time (BACKUP_DIR unset)" in notes.sent[0][1]


@pytest.mark.asyncio
@pytest.mark.parametrize("error, active, message", [
    (None, "neon", "reachable"),
    (OSError("connection refused"), "neon", "not over quota"),
    (Exception(QUOTA), "local", "nothing to check"),
])
async def test_startup_leaves_everything_else_alone(tmp_path, monkeypatch, error, active, message):
    async def neon_error(url):
        return error

    monkeypatch.setattr(failover, "_neon_error", neon_error)
    cfg, notes = _settings(tmp_path), FakeNotifier()
    save_state(cfg.db_state_path, DatabaseState(active=active))
    assert message in await failover.startup_check(cfg, notes)
    assert load_state(cfg.db_state_path).active == active and notes.sent == []


def test_start_sh_checks_before_migrating():
    from pathlib import Path

    script = (Path(__file__).resolve().parents[1] / "start.sh").read_text()
    assert script.index("python -m app.services.failover || true") < script.index("alembic upgrade head")


# -- the monitor's automatic switches --------------------------------------------------------------


class FakeClient:
    def __init__(self, *answers):
        self.answers = list(answers)

    async def fetch(self):
        return self.answers.pop(0)


def _usage(transfer: int, start: str = "2026-12-01T00:00:00Z") -> NeonUsage:
    return NeonUsage(transfer, 0, start, None, datetime.now(timezone.utc))


def _monitor(tmp_path, *usages, **kw):
    notes = FakeNotifier()
    return NeonMonitor(_settings(tmp_path, **kw), client=FakeClient(*usages), notifier=notes), notes


@pytest.mark.asyncio
async def test_at_the_switch_threshold_the_monitor_copies_and_switches(tmp_path, switches):
    mon, notes = _monitor(tmp_path, _usage(1 * GB), _usage(int(4.6 * GB)), _usage(int(4.8 * GB)))
    await mon.check()
    assert switches == []
    await mon.check()
    assert switches == [{"to": "local", "copy": True, "force": False, "notify": False}]
    assert "switching to it now" in notes.sent[-2][1]
    assert notes.sent[-1][:1] == ("API now on the local database",) and notes.sent[-1][2] == GREEN
    await mon.check()                                                 # already on local
    assert len(switches) == 1


@pytest.mark.asyncio
async def test_the_monitor_does_not_switch_when_off_or_unconfigured(tmp_path, switches):
    for kw in ({"db_auto_switch": False}, {"local_database_url": ""}):
        mon, notes = _monitor(tmp_path / next(iter(kw)), _usage(int(4.8 * GB)), **kw)
        await mon.check()
        assert "Automatic switching is off" in notes.sent[-1][1]
    assert switches == []


@pytest.mark.asyncio
async def test_a_failed_automatic_switch_alerts_once_and_retries(tmp_path, switches):
    switches.fail = db_switch.SwitchError("copying neon to local: pg_restore failed")
    mon, notes = _monitor(tmp_path, *[_usage(int(4.6 * GB))] * 3)
    await mon.check()
    await mon.check()
    assert len(switches) == 2 and mon.switch_failures == 2
    failures = [n for n in notes.sent if n[0] == "Automatic switch to local failed"]
    assert len(failures) == 1
    switches.fail = None
    await mon.check()
    assert mon.switch_failures == 0 and notes.sent[-1][0] == "API now on the local database"


@pytest.mark.asyncio
async def test_a_copy_refused_over_quota_takes_the_emergency_path(tmp_path, switches, monkeypatch):
    switches.fail = db_switch.SwitchError(f"copying neon to local: pg_dump: {QUOTA}")
    seen = []

    async def emergency(cfg, notifier):
        seen.append(cfg)
        return True

    monkeypatch.setattr(failover, "emergency_switch", emergency)
    mon, notes = _monitor(tmp_path, _usage(int(5.2 * GB)))
    await mon.check()
    assert len(seen) == 1 and mon.switch_failures == 0


@pytest.mark.asyncio
async def test_after_the_reset_the_monitor_switches_back_and_retries_until_it_works(tmp_path, switches):
    mon, notes = _monitor(tmp_path, _usage(int(5.5 * GB)), _usage(10_000, "2027-01-01T00:00:00Z"),
                          _usage(20_000, "2027-01-01T00:00:00Z"))
    save_state(mon.cfg.db_state_path, DatabaseState(
        active="local", period_start="2026-12-01T00:00:00Z", last_transfer_bytes=int(5.5 * GB),
        alerts_sent=["transfer:50", "transfer:90"]))
    await mon.check()                                                 # still over: stays on local
    assert switches == []

    switches.fail = db_switch.SwitchError("couldn't connect to neon: OSError")
    await mon.check()                                                 # reset: first try fails
    assert [c["to"] for c in switches] == ["neon"] and switches[0]["copy"] is True
    assert load_state(mon.cfg.db_state_path).sync_back_pending
    assert any("Copying the local data back" in n[1] for n in notes.sent)

    switches.fail = None
    await mon.check()                                                 # retried at the next check
    state = load_state(mon.cfg.db_state_path)
    assert state.active == "neon" and not state.sync_back_pending
    assert notes.sent[-1][0] == "API now on the neon database"


@pytest.mark.asyncio
async def test_after_the_reset_a_stale_copy_only_alerts(tmp_path, switches):
    mon, notes = _monitor(tmp_path, _usage(10_000, "2027-01-01T00:00:00Z"))
    save_state(mon.cfg.db_state_path, DatabaseState(
        active="local", stale_since="2026-12-18T00:00:00+00:00", period_start="2026-12-01T00:00:00Z",
        last_transfer_bytes=int(5.5 * GB)))
    await mon.check()
    assert switches == []
    assert not load_state(mon.cfg.db_state_path).sync_back_pending
    reconcile = [n for n in notes.sent if "reconciling" in n[0]]
    assert len(reconcile) == 1 and reconcile[0][2] == RED and "database/reconcile" in reconcile[0][1]


@pytest.mark.asyncio
async def test_the_monitor_waits_for_a_running_switch_before_saving(tmp_path, switches):
    mon, _ = _monitor(tmp_path, _usage(1 * GB))
    async with db_switch.state_lock:
        check = asyncio.create_task(mon.check())
        await asyncio.sleep(0.05)
        assert not check.done()
        save_state(mon.cfg.db_state_path, DatabaseState(active="local"))   # what the switch saved
    await check
    assert load_state(mon.cfg.db_state_path).active == "local"
