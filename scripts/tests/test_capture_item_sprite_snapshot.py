"""capture_item_sprite_snapshot.py (#422): pages through /items and refuses a
capture taken with the sprite service overlay on. No network: `get` is faked."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import capture_item_sprite_snapshot as capture  # noqa: E402

UP = "https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/items/"


def _pages(*pages):
    def get(base, path):
        page = int(path.split("page=")[1].split("&")[0])
        return {"total_pages": len(pages), "items": pages[page - 1]}
    return get


def test_captures_every_page_sorted(monkeypatch, tmp_path):
    monkeypatch.setattr(capture, "get", _pages(
        [{"name": "leftovers", "sprite": UP + "leftovers.png"}, {"name": "pink-bow", "sprite": None}],
        [{"name": "leek", "sprite": ""}],
    ))
    out = tmp_path / "items.json"
    assert capture.main(["--out", str(out)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert list(data["items"]) == ["leek", "leftovers", "pink-bow"]
    assert data["items"] == {"leek": None, "leftovers": UP + "leftovers.png", "pink-bow": None}


def test_refuses_overlaid_sprites(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(capture, "get", _pages(
        [{"name": "leftovers", "sprite": "https://sprites.example.test/files/pokesprite/r/items/leftovers.png"}],
    ))
    out = tmp_path / "items.json"
    assert capture.main(["--out", str(out)]) == 1
    assert not out.exists() and "overlay is on" in capsys.readouterr().err
