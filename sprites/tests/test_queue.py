"""Admin unmatched queue and imports pages (#359, part 3): assigning and
ignoring files through the admin API (at once, and across rebuilds), the
queue's states, the import history and the Imports page's diff."""

from __future__ import annotations

import httpx
import pytest

from app.admin.jobs import Job
from app.config import Settings
from app.importers import git_import, history
from app.importers import run as run_mod
from app.importers.revisions import RevisionStore
from app.index.build import queue_rows
from app.index.db import connect, index_path
from tests.test_notify import _notifier, fake_sources  # noqa: F401 (fixture)
from tests.test_ui import UI, client, flushes, settings, signed_in  # noqa: F401 (fixtures)

@pytest.fixture
def queue(settings):
    """Two unmatched files: Mystery.png (to do, guess giratina-origin) and a
    CAP sprite (expected)."""
    conn = connect(index_path(settings.data_dir))
    conn.execute("INSERT INTO asset VALUES (950, 'showdown', 'dex/syclant.png', 'battle_front', NULL, NULL,"
                 " 'dex', 0, 0, 0, 1, 1, 'x', 1)")
    conn.execute("INSERT INTO unmatched VALUES (950, 'Create-A-Pokémon (CAP)', NULL, 1)")
    conn.execute("INSERT INTO asset VALUES (951, 'koenig', 'Mystery.png', 'icon', NULL, NULL,"
                 " 'default', 0, 0, 0, 1, 1, 'y', 1)")
    conn.execute("INSERT INTO unmatched VALUES (951, 'no PokéAPI name', 'giratina-origin', 0)")
    conn.close()
    return settings


def _status(client, status):
    return client.get(f"/v1/admin/unmatched?status={status}", headers=UI).json()


FILE = "/v1/admin/files/keys?source=koenig&path=Mystery.png"
IGNORE = "/v1/admin/files/ignored?source=koenig&path=Mystery.png"


# ── API ──────────────────────────────────────────────────────────────────────


def test_assign_takes_effect_at_once_and_can_be_removed(signed_in, queue, flushes):
    assert _status(signed_in, "todo")["files"][0]["path"] == "Mystery.png"
    r = signed_in.put(FILE, json={"keys": ["Giratina-Origin", "giratina-origin", " shellos-east "]}, headers=UI)
    assert r.status_code == 200 and r.json()["keys"] == ["giratina-origin", "shellos-east"]
    assert flushes == [[422, 487, 10007]]  # both keys' Pokémon and their species' defaults
    assert _status(signed_in, "todo")["count"] == 0
    assert _status(signed_in, "assigned")["files"] == [{
        "source": "koenig", "path": "Mystery.png", "domain": "pokemon", "reason": "no PokéAPI name", "guess": "giratina-origin",
        "keys": ["giratina-origin", "shellos-east"]}]
    # The Pokémon page lists it now, without a rebuild.
    assert "koenig/cccccccccccc/Mystery.png" in signed_in.get("/admin/pokemon/shellos-east").text
    # Replacing the keys drops the old one; [] removes them and puts it back in the queue.
    signed_in.put(FILE, json={"keys": ["giratina-origin"]}, headers=UI)
    assert "Mystery.png" not in signed_in.get("/admin/pokemon/shellos-east").text
    assert signed_in.put(FILE, json={"keys": []}, headers=UI).status_code == 200
    assert _status(signed_in, "todo")["count"] == 1 and _status(signed_in, "assigned")["count"] == 0


def test_assigning_an_alias_gives_the_file_to_its_pokemon(signed_in, queue):
    # #390: shellos-west is Shellos; the file is Shellos's, as the matcher would file it.
    r = signed_in.put(FILE, json={"keys": ["shellos-west", "shellos"]}, headers=UI)
    assert r.status_code == 200 and r.json()["keys"] == ["shellos"]
    assert _status(signed_in, "assigned")["files"][0]["keys"] == ["shellos"]


@pytest.mark.parametrize("path, body, status", [
    (FILE, {"keys": ["missingno"]}, 404),
    (FILE, {"keys": "giratina-origin"}, 422),
    (FILE, {}, 422),
    ("/v1/admin/files/keys?source=koenig&path=nope.png", {"keys": ["giratina-origin"]}, 422),
])
def test_assign_validation(signed_in, queue, path, body, status):
    assert signed_in.put(path, json=body, headers=UI).status_code == status


def test_a_matched_key_survives_removing_the_same_key_by_hand(signed_in, queue):
    conn = connect(index_path(queue.data_dir))
    asset_id, key = conn.execute("SELECT asset_id, pokemon_key FROM asset_key LIMIT 1").fetchone()
    source, path = conn.execute("SELECT source_id, path FROM asset WHERE id = ?", (asset_id,)).fetchone()
    conn.close()
    url = f"/v1/admin/files/keys?source={source}&path={path}"
    signed_in.put(url, json={"keys": [key]}, headers=UI)
    signed_in.put(url, json={"keys": []}, headers=UI)
    conn = connect(index_path(queue.data_dir))
    assert conn.execute("SELECT match FROM asset_key WHERE asset_id = ? AND pokemon_key = ?",
                        (asset_id, key)).fetchone()[0] == "auto"
    conn.close()


def test_ignore_and_put_back(signed_in, queue):
    assert signed_in.put(IGNORE, json={"note": " a test card "}, headers=UI).status_code == 200
    assert _status(signed_in, "todo")["count"] == 0
    assert _status(signed_in, "ignored")["files"][0]["note"] == "a test card"
    assert signed_in.delete(IGNORE, headers=UI).status_code == 200
    assert signed_in.delete(IGNORE, headers=UI).status_code == 404
    assert _status(signed_in, "todo")["count"] == 1
    # An assigned file is in use: it can't be ignored, and assigning un-ignores.
    signed_in.put(IGNORE, json={}, headers=UI)
    signed_in.put(FILE, json={"keys": ["giratina-origin"]}, headers=UI)
    assert _status(signed_in, "ignored")["count"] == 0
    assert signed_in.put(IGNORE, json={}, headers=UI).status_code == 409


def test_old_unmatched_parameters_still_work(signed_in, queue):
    assert signed_in.get("/v1/admin/unmatched?known=true", headers=UI).json()["count"] == 1
    assert signed_in.get("/v1/admin/unmatched?status=bogus", headers=UI).status_code == 422


def test_queue_needs_admin(client, queue):
    assert client.put(FILE, json={"keys": ["giratina-origin"]}).status_code in (401, 403)
    assert client.put(IGNORE, json={}).status_code in (401, 403)


# ── pages ────────────────────────────────────────────────────────────────────


def test_unmatched_page(signed_in, queue):
    html = signed_in.get("/admin/unmatched").text
    assert 'aria-current="page">To do (1)' in html and "Expected extras (1)" in html
    assert 'data-path="Mystery.png"' in html and 'value="giratina-origin"' in html  # the guess, ready to assign
    assert '<option value="shellos-east">' in html  # every key, for the input's suggestions
    expected = signed_in.get("/admin/unmatched?status=expected").text
    assert "<summary>Create-A-Pokémon (CAP)" in expected and "dex/syclant.png" in expected
    filtered = signed_in.get("/admin/unmatched?status=expected&source=koenig").text
    assert "syclant" not in filtered and "No expected extras" in filtered
    assert "Nothing to do" in signed_in.get("/admin/unmatched?source=showdown").text
    assert signed_in.get("/admin/unmatched?status=nope&source=nope").status_code == 200
    signed_in.put(FILE, json={"keys": ["giratina-origin"]}, headers=UI)
    assigned = signed_in.get("/admin/unmatched?status=assigned").text
    assert '<a href="/admin/pokemon/giratina-origin">' in assigned and "unassign" in assigned


def test_imports_page_shows_revisions_diff_and_last_run(signed_in, settings, tmp_path):
    root = tmp_path / "upstream"
    for name, text in (("a.png", "1"), ("b.png", "2"), ("c.png", "3")):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    store = RevisionStore(settings, "bamq")
    store.publish("rev1", "rev1-full", root, ["a.png", "b.png"])
    (root / "b.png").write_text("changed")
    store.publish("rev2", "rev2-full", root, ["b.png", "c.png"])
    history.record(settings, {"sources": ["bamq"], "force": False, "trigger": "command line",
                              "started_at": "t0", "finished_at": "t1", "status": "done",
                              "imported": ["bamq"], "up_to_date": [], "failed": {}, "index": "rebuilt"})
    html = signed_in.get("/admin/imports").text
    assert 'id="source-bamq"' in html and "<code title=\"rev2-full\">rev2</code>" in html
    assert 'hx-get="/admin/imports/bamq/diff"' in html
    assert "Last import" in html and "from command line" in html and "Imported: bamq" in html
    assert "Not imported yet" in html  # the other sources
    diff = signed_in.get("/admin/imports/bamq/diff").text
    assert "<strong>1</strong> added, <strong>1</strong> removed, <strong>1</strong> changed" in diff
    assert "<code>c.png</code>" in diff
    assert signed_in.get("/admin/imports/nope/diff").status_code == 404


def test_job_panel_polls_while_running(signed_in):
    jobs = signed_in.app.state.import_jobs
    jobs.current = Job(sources=["koenig"], force=True, log=["koenig: fetching"])
    html = signed_in.get("/admin/imports/job").text
    assert 'hx-trigger="every 2s"' in html and "Importing" in html and "koenig: fetching" in html
    jobs.current.status = "done"
    html = signed_in.get("/admin/imports/job").text
    assert "every 2s" not in html and "Last import" in html


def test_maintenance_pages_need_a_session(client):
    for path in ("/admin/unmatched", "/admin/imports"):
        assert client.get(path).status_code == 303
    for path in ("/admin/imports/job", "/admin/imports/bamq/diff"):
        assert client.get(path).status_code == 401


# ── import history ───────────────────────────────────────────────────────────


def test_runs_are_recorded(tmp_path, fake_sources):
    settings = Settings(data_dir=tmp_path)
    n, _ = _notifier(tmp_path, lambda r: httpx.Response(204))
    run_mod.run_imports(settings, ["bamq", "koenig"], log=lambda m: None, trigger="admin API", notifier=n)
    last = history.last_run(settings)
    assert last["status"] == "failed" and last["trigger"] == "admin API" and last["imported"] == ["bamq"]
    assert last["failed"] == {"koenig": "koenig: git fetch failed"} and last["finished_at"]


def test_crashes_are_recorded(tmp_path, fake_sources, monkeypatch):
    monkeypatch.setattr(git_import, "import_git_source", lambda *a, **k: 1 / 0)
    n, _ = _notifier(tmp_path, lambda r: httpx.Response(204))
    with pytest.raises(ZeroDivisionError):
        run_mod.run_imports(Settings(data_dir=tmp_path), ["bamq"], log=lambda m: None, notifier=n)
    last = history.last_run(Settings(data_dir=tmp_path))
    assert last["status"] == "crashed" and "ZeroDivisionError" in last["error"]


def test_queue_rows_reject_unknown_status(settings):
    conn = connect(index_path(settings.data_dir))
    with pytest.raises(ValueError):
        queue_rows(conn, "bogus")
    conn.close()
