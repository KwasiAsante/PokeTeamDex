"""Neon usage monitor (#558): reading Neon's project usage, alerting once per
billing period at the thresholds, spotting a reset, and GET /admin/database.
No network: Neon's API and Discord are httpx mock transports or fakes."""

import json
from datetime import datetime, timezone

import httpx
import pytest
from fastapi import HTTPException

from app.core.config import Settings
from app.services.db_state import DatabaseState, load_state, save_state
from app.services.neon_monitor import (
    FAILURES_BEFORE_ALERT,
    NeonClient,
    NeonMonitor,
    NeonUsage,
    NeonUsageError,
)
from app.services.notify import GREEN, ORANGE, RED, Notifier

GB = 1_000_000_000


def _project(transfer: int = 0, compute: int = 0, start: str = "2026-12-01T00:00:00Z", **extra) -> dict:
    return {"project": {
        "id": "proj-1", "name": "poketeamdex", "owner_id": "someone",
        "data_transfer_bytes": transfer, "compute_time_seconds": compute,
        "active_time_seconds": 10, "consumption_period_start": start,
        "consumption_period_end": "2027-01-01T00:00:00Z", **extra,
    }}


class FakeNotifier:
    enabled = True

    def __init__(self):
        self.sent: list[tuple[str, str, int]] = []

    async def send(self, title, description="", *, color=0, fields=None):
        self.sent.append((title, description, color))
        return None


class FakeClient:
    """Answers each fetch with the next item: a NeonUsage, or an exception."""

    def __init__(self, *answers):
        self.answers = list(answers)

    async def fetch(self):
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def _usage(transfer: int, compute: int = 0, start: str = "2026-12-01T00:00:00Z") -> NeonUsage:
    return NeonUsage(transfer, compute, start, None, datetime.now(timezone.utc))


def _settings(tmp_path, **kw) -> Settings:
    base = dict(database_url="postgresql+asyncpg://x:y@h/d", secret_key="x",
                neon_api_key="key", neon_project_id="proj-1",
                db_state_path=str(tmp_path / "state" / "database.json"))
    return Settings(**{**base, **kw})


def _monitor(tmp_path, *answers, **kw):
    notifier = FakeNotifier()
    mon = NeonMonitor(_settings(tmp_path, **kw), client=FakeClient(*answers), notifier=notifier)
    return mon, notifier


# -- Neon client ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_client_reads_the_projects_usage_fields():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        return httpx.Response(200, json=_project(transfer=3 * GB, compute=7200))

    client = NeonClient("https://console.neon.tech/api/v2/", "secret-key", "proj-1",
                        transport=httpx.MockTransport(handler))
    usage = await client.fetch()
    assert seen == {"url": "https://console.neon.tech/api/v2/projects/proj-1", "auth": "Bearer secret-key"}
    assert (usage.transfer_bytes, usage.compute_seconds) == (3 * GB, 7200)
    assert usage.period_start == "2026-12-01T00:00:00Z"
    assert usage.period_end == "2027-01-01T00:00:00Z"
    # Only the usage fields are kept, not the rest of the project.
    assert set(usage.raw) == {"data_transfer_bytes", "compute_time_seconds", "active_time_seconds",
                              "consumption_period_start", "consumption_period_end"}


@pytest.mark.asyncio
@pytest.mark.parametrize("response, message", [
    (httpx.Response(401, json={"message": "no"}), "HTTP 401"),
    (httpx.Response(200, json={"project": {"id": "proj-1"}}), "no usage fields"),
    (httpx.Response(200, text="not json"), "no usage fields"),
])
async def test_client_errors(response, message):
    client = NeonClient("https://n.test", "secret-key", "p", transport=httpx.MockTransport(lambda r: response))
    with pytest.raises(NeonUsageError, match=message):
        await client.fetch()


@pytest.mark.asyncio
async def test_client_network_error_never_shows_the_key():
    def handler(request):
        raise httpx.ConnectError("boom secret-key", request=request)

    client = NeonClient("https://n.test", "secret-key", "p", transport=httpx.MockTransport(handler))
    with pytest.raises(NeonUsageError) as info:
        await client.fetch()
    assert "secret-key" not in str(info.value)


# -- thresholds ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_below_the_alert_threshold_nothing_is_sent(tmp_path):
    mon, sent = _monitor(tmp_path, _usage(1 * GB))
    await mon.check()
    assert sent.sent == []
    state = load_state(mon.cfg.db_state_path)
    assert state.last_transfer_bytes == 1 * GB and state.alerts_sent == []


@pytest.mark.asyncio
async def test_each_threshold_alerts_once_per_period(tmp_path):
    mon, sent = _monitor(tmp_path, _usage(int(2.6 * GB)), _usage(int(2.8 * GB)),
                         _usage(int(4.6 * GB)), _usage(int(4.7 * GB)))
    await mon.check()                                   # 52%: the 50% alert
    await mon.check()                                   # 56%: nothing new
    assert [c for _, _, c in sent.sent] == [ORANGE]
    assert "52%" in sent.sent[0][0]
    await mon.check()                                   # 92%: the 90% alert
    await mon.check()
    assert [c for _, _, c in sent.sent] == [ORANGE, RED]
    assert "refuses every connection" in sent.sent[1][1]
    assert load_state(mon.cfg.db_state_path).alerts_sent == ["transfer:50", "transfer:90"]


@pytest.mark.asyncio
async def test_a_jump_past_both_thresholds_sends_one_alert(tmp_path):
    mon, sent = _monitor(tmp_path, _usage(int(4.8 * GB)))
    await mon.check()
    assert [c for _, _, c in sent.sent] == [RED]
    assert load_state(mon.cfg.db_state_path).alerts_sent == ["transfer:50", "transfer:90"]


@pytest.mark.asyncio
async def test_compute_alerts_and_can_be_turned_off(tmp_path):
    mon, sent = _monitor(tmp_path, _usage(0, compute=200_000))
    await mon.check()                                   # 55% of 360,000
    assert sent.sent[0][0].startswith("Neon compute at 56%")

    off, sent_off = _monitor(tmp_path / "off", _usage(0, compute=999_999), neon_compute_limit_seconds=0)
    await off.check()
    assert sent_off.sent == []
    assert [lim.key for lim in off.limits(_usage(0))] == ["transfer"]


@pytest.mark.asyncio
async def test_a_restart_does_not_repeat_an_alert(tmp_path):
    first, sent1 = _monitor(tmp_path, _usage(3 * GB))
    await first.check()
    again, sent2 = _monitor(tmp_path, _usage(int(3.1 * GB)))   # same state file
    await again.check()
    assert len(sent1.sent) == 1 and sent2.sent == []


# -- reset ------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_reset_is_announced_and_clears_the_alerts(tmp_path):
    mon, sent = _monitor(tmp_path, _usage(int(4.6 * GB)),
                         _usage(1_000_000, start="2027-01-01T00:00:00Z"),
                         _usage(3 * GB, start="2027-01-01T00:00:00Z"))
    await mon.check()
    await mon.check()                                   # totals fell: new period
    assert sent.sent[-1][0] == "Neon quota reset" and sent.sent[-1][2] == GREEN
    assert load_state(mon.cfg.db_state_path).alerts_sent == []
    await mon.check()                                   # alerts again in the new period
    assert "60%" in sent.sent[-1][0]


@pytest.mark.parametrize("last, now, last_start, now_start, reset", [
    (4 * GB, 1 * GB, "a", "a", True),        # fell by more than half
    (4 * GB, 3 * GB, "a", "a", False),       # same period, small dip: not a reset
    (4 * GB, 3 * GB, "a", "b", True),        # new period and lower
    (1 * GB, 2 * GB, "a", "b", False),       # period moved but totals grew
    (None, 0, None, "a", False),             # first reading
])
def test_reset_detection(last, now, last_start, now_start, reset):
    state = DatabaseState(period_start=last_start, last_transfer_bytes=last, last_compute_seconds=None)
    assert NeonMonitor._is_reset(state, _usage(now, start=now_start)) is reset


# -- failures --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_failures_alert_once_then_recovery_is_announced(tmp_path):
    errors = [NeonUsageError("Neon API answered HTTP 500")] * (FAILURES_BEFORE_ALERT + 1)
    mon, sent = _monitor(tmp_path, *errors, _usage(0))
    for _ in errors:
        assert await mon.check() is None
    assert [t for t, _, _ in sent.sent] == ["Neon usage can't be checked"]
    assert mon.last_error == "Neon API answered HTTP 500"
    await mon.check()
    assert sent.sent[-1][0] == "Neon usage checks are working again"
    assert mon.consecutive_failures == 0 and mon.last_error is None


def test_monitor_is_off_without_key_or_project(tmp_path):
    assert not NeonMonitor(_settings(tmp_path, neon_api_key="")).enabled
    assert not NeonMonitor(_settings(tmp_path, neon_project_id="")).enabled
    mon = NeonMonitor(_settings(tmp_path, neon_api_key=""))
    mon.start()                                         # no task, no event loop needed
    assert mon._task is None


# -- state file ------------------------------------------------------------------------


def test_state_round_trips_and_survives_a_bad_file(tmp_path):
    path = str(tmp_path / "s" / "database.json")
    assert load_state(path) == DatabaseState()
    assert save_state(path, DatabaseState(period_start="p", alerts_sent=["transfer:50"]))
    assert load_state(path).alerts_sent == ["transfer:50"]
    (tmp_path / "s" / "database.json").write_text("{not json")
    assert load_state(path) == DatabaseState()
    (tmp_path / "s" / "database.json").write_text(json.dumps({"active": "local", "future_key": 1}))
    assert load_state(path).active == "local"


def test_state_that_cant_be_saved_is_not_fatal(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")                             # a file where the folder should be
    assert save_state(str(blocker / "database.json"), DatabaseState()) is False


# -- notifier -----------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_notifier_off_without_a_url():
    assert await Notifier("").send("hello") is None


@pytest.mark.asyncio
async def test_notifier_posts_an_embed_and_retries_once_when_rate_limited():
    posts = []

    def handler(request):
        posts.append(json.loads(request.content))
        if len(posts) == 1:
            return httpx.Response(429, json={"retry_after": 0})
        return httpx.Response(204)

    url = "https://discord.test/api/webhooks/1/secret"
    assert await Notifier(url, transport=httpx.MockTransport(handler)).send("Title", "Body", color=RED) is None
    assert len(posts) == 2
    embed = posts[1]["embeds"][0]
    assert (embed["title"], embed["description"], embed["color"]) == ("Title", "Body", RED)
    assert posts[1]["allowed_mentions"] == {"parse": []}


@pytest.mark.asyncio
async def test_notifier_failure_hides_the_webhook_url():
    url = "https://discord.test/api/webhooks/1/secret"

    def handler(request):
        raise httpx.ConnectError(f"cannot reach {url}", request=request)

    warning = await Notifier(url, transport=httpx.MockTransport(handler)).send("x")
    assert warning and url not in warning and "<webhook>" in warning


# -- GET /admin/database ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_admin_database_needs_the_secret_and_reports_usage(tmp_path, monkeypatch):
    from app.routers import admin

    mon, _ = _monitor(tmp_path, _usage(int(2.5 * GB), compute=36_000))
    monkeypatch.setattr("app.services.neon_monitor.neon_monitor", mon)
    monkeypatch.setattr(admin.settings, "notify_update_secret", "s3cret")

    with pytest.raises(HTTPException) as info:
        await admin.database_status(x_admin_secret="wrong", refresh=False)
    assert info.value.status_code == 401

    before = await admin.database_status(x_admin_secret="s3cret", refresh=False)
    assert before.usage is None and before.active == "neon" and before.monitor.enabled

    after = await admin.database_status(x_admin_secret="s3cret", refresh=True)
    assert after.usage.transfer.percent == 50.0
    assert after.usage.compute.percent == 10.0
    assert after.alerts_sent == ["transfer:50"]
