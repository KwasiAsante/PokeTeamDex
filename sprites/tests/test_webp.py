"""Animated PNG → lossless animated WebP copies (app.importers.webp)."""

import io
from pathlib import Path

import pytest
from PIL import Image

from app.config import Settings
from app.importers.__main__ import main as importers_main
from app.importers.revisions import RevisionStore
from app.importers.webp import convert, derive_webp, is_apng, is_candidate, load_derived, timeline
from app.index.build import build_index
from app.index.db import connect, index_path

FIXTURE_CSV = Path(__file__).parent / "fixtures" / "pokeapi_csv"
EMERALD = "sprites/pokemon/versions/generation-iii/emerald/animated/6.png"
EMERALD_WEBP = EMERALD.removesuffix(".png") + ".webp"
HGSS_STATIC = "sprites/pokemon/versions/generation-iv/heartgold-soulsilver/animated/25.png"
DURATIONS = [100, 200, 150]


def _frames():
    out = []
    for i, colour in enumerate([(255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255)]):
        im = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
        im.putpixel((i, i), colour)
        out.append(im)
    return out


def apng() -> bytes:
    frames = _frames()
    buf = io.BytesIO()
    frames[0].save(buf, "PNG", save_all=True, append_images=frames[1:], duration=DURATIONS, loop=0)
    return buf.getvalue()


def static_png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", (8, 8), (1, 2, 3, 255)).save(buf, "PNG")
    return buf.getvalue()


def _publish(settings: Settings, source: str, files: dict[str, bytes], revision: str) -> RevisionStore:
    root = settings.data_dir / "upstream" / source / revision
    for rel, data in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(data)
    store = RevisionStore(settings, source)
    store.publish(revision, f"{source}@{revision}", root, list(files))
    return store


def _quiet(*_a, **_k):
    pass


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(data_dir=tmp_path / "data")


# ── detection and conversion ─────────────────────────────────────────────────

def test_candidates_are_pngs_in_animated_folders():
    assert is_candidate(EMERALD)
    assert not is_candidate("sprites/pokemon/versions/generation-v/black-white/animated/6.gif")
    assert not is_candidate("sprites/pokemon/versions/generation-iii/emerald/6.png")


def test_is_apng(tmp_path):
    (tmp_path / "a.png").write_bytes(apng())
    (tmp_path / "s.png").write_bytes(static_png())
    (tmp_path / "x.png").write_bytes(b"not a png")
    assert is_apng(tmp_path / "a.png")
    assert not is_apng(tmp_path / "s.png")
    assert not is_apng(tmp_path / "x.png")


def test_convert_keeps_every_frame_timing_and_pixel(tmp_path):
    (tmp_path / "a.png").write_bytes(apng())
    assert convert(tmp_path / "a.png", tmp_path / "a.webp") == 3
    with Image.open(tmp_path / "a.webp") as out:
        assert out.format == "WEBP" and out.n_frames == 3
        for i, expected in enumerate(_frames()):
            out.seek(i)
            assert out.convert("RGBA").tobytes() == expected.tobytes()  # lossless, alpha included
    assert _anmf_durations((tmp_path / "a.webp").read_bytes()) == DURATIONS


def test_identical_frames_may_merge_but_the_timeline_matches(tmp_path):
    a, b = _frames()[:2]
    buf = io.BytesIO()
    a.save(buf, "PNG", save_all=True, append_images=[a, a, b], duration=[16.7, 16.7, 16.7, 400], loop=0)
    (tmp_path / "a.png").write_bytes(buf.getvalue())
    assert convert(tmp_path / "a.png", tmp_path / "a.webp") <= 4
    with Image.open(tmp_path / "a.png") as src, Image.open(tmp_path / "a.webp") as out:
        assert [px for _d, px, _n in timeline(src)] == [px for _d, px, _n in timeline(out)]


def _anmf_durations(data: bytes) -> list[int]:
    """Frame durations as a browser reads them: the 24-bit field at offset
    12 of each ANMF chunk's payload."""
    out, pos = [], 12  # past "RIFF", size, "WEBP"
    while pos + 8 <= len(data):
        ctype, size = data[pos:pos + 4], int.from_bytes(data[pos + 4:pos + 8], "little")
        if ctype == b"ANMF":
            out.append(int.from_bytes(data[pos + 8 + 12:pos + 8 + 15], "little"))
        pos += 8 + size + (size & 1)
    return out


# ── import step ──────────────────────────────────────────────────────────────

def test_derive_adds_webp_and_leaves_the_png_untouched(settings):
    original = apng()
    store = _publish(settings, "pokeapi", {EMERALD: original, HGSS_STATIC: static_png()}, "r1")
    derived = derive_webp(store, "r1", None, log=_quiet)
    root = store.source_dir / "r1"
    assert (root / EMERALD).read_bytes() == original
    assert (root / EMERALD_WEBP).is_file()
    assert list(derived) == [EMERALD]  # a static PNG in animated/ isn't converted
    assert derived[EMERALD][0] == EMERALD_WEBP
    assert load_derived(store, "r1") == derived
    assert store.load_manifest("r1").keys() == {EMERALD, HGSS_STATIC}  # manifest stays upstream's


def test_unchanged_png_reuses_the_previous_webp(settings):
    store = _publish(settings, "pokeapi", {EMERALD: apng()}, "r1")
    derive_webp(store, "r1", None, log=_quiet)
    _publish(settings, "pokeapi", {EMERALD: apng()}, "r2")
    lines = []
    derive_webp(store, "r2", "r1", log=lines.append)
    assert (store.source_dir / "r2" / EMERALD_WEBP).stat().st_ino == \
        (store.source_dir / "r1" / EMERALD_WEBP).stat().st_ino
    assert "0 converted, 1 reused" in lines[-1]


def test_a_broken_apng_warns_and_keeps_the_png(settings):
    broken = apng()
    broken = broken[: len(broken) // 2]  # acTL is intact, the frames aren't
    store = _publish(settings, "pokeapi", {EMERALD: broken}, "r1")
    warnings = []
    assert derive_webp(store, "r1", None, log=_quiet, warn=warnings.append) == {}
    assert warnings and "serving the PNG" in warnings[0]
    assert not (store.source_dir / "r1" / EMERALD_WEBP).exists()


def test_prune_drops_old_derived_records(settings):
    store = _publish(settings, "pokeapi", {EMERALD: apng()}, "r1")
    derive_webp(store, "r1", None, log=_quiet)
    for rev in ("r2", "r3"):
        _publish(settings, "pokeapi", {EMERALD: apng()}, rev)
    assert any(p.name == "r1.json" and p.parent.name == "derived" for p in store.prunable())


# ── index, pins and the one-time command ────────────────────────────────────

@pytest.fixture
def indexed(settings) -> Settings:
    names = {f"data/v2/csv/{p.name}": p.read_bytes() for p in FIXTURE_CSV.glob("*.csv")}
    _publish(settings, "pokeapi-data", names, "r1")
    store = _publish(settings, "pokeapi", {EMERALD: apng()}, "r1")
    conn = connect(index_path(settings.data_dir))
    conn.execute("INSERT INTO pref_pin (pokemon_key, field, gen, source_id, path, note) VALUES ('charizard', 'game_front', 3, 'pokeapi', ?, '')", (EMERALD,))
    conn.commit()
    conn.close()
    derive_webp(store, "r1", None, log=_quiet)
    build_index(settings, log=_quiet)
    return settings


def test_index_serves_the_webp_with_the_pngs_match(indexed):
    conn = connect(index_path(indexed.data_dir))
    rows = conn.execute("SELECT path, kind, gen, game, style FROM asset WHERE source_id = 'pokeapi'").fetchall()
    assert [tuple(r) for r in rows] == [(EMERALD_WEBP, "battle_front", 3, "emerald", "animated")]
    keys = conn.execute("SELECT pokemon_key FROM asset_key").fetchall()
    assert [r[0] for r in keys] == ["charizard"]


def test_pins_on_the_png_move_to_the_webp(indexed):
    conn = connect(index_path(indexed.data_dir))
    paths = [r[0] for r in conn.execute("SELECT path FROM pref_pin WHERE pokemon_key = 'charizard'")]
    assert paths == [EMERALD_WEBP]


def test_convert_webp_command_handles_already_imported_revisions(settings, monkeypatch):
    names = {f"data/v2/csv/{p.name}": p.read_bytes() for p in FIXTURE_CSV.glob("*.csv")}
    _publish(settings, "pokeapi-data", names, "r1")
    _publish(settings, "pokeapi", {EMERALD: apng()}, "r1")  # imported before this feature
    assert importers_main(["convert-webp", "pokeapi"], settings) == 0
    assert (settings.files_dir / "pokeapi" / "r1" / EMERALD_WEBP).is_file()
    conn = connect(index_path(settings.data_dir))
    assert conn.execute("SELECT path FROM asset WHERE source_id = 'pokeapi'").fetchone()[0] == EMERALD_WEBP
