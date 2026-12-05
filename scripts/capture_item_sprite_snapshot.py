"""Capture every item sprite the backend's catalog serves before #420 (#422).

Before #420 the catalog's `/items` sprite is PokéAPI's own URL. #420 swaps it
for the sprite service's pick. This script records the catalog's own URLs;
`python -m app.lookup snapshot --items` in the sprite service then reports,
item by item, what the switch changes.

    python scripts/capture_item_sprite_snapshot.py --backend http://localhost:8009

The backend must answer with the overlay off: a backend from before #420, or
one started with an empty SPRITE_SERVICE_URL. The script refuses to save a
sprite that isn't a PokéAPI URL, since that means the overlay was on.

Writes sprites/tests/fixtures/item_snapshot.json. Re-run only on purpose:
the file is the baseline the item report compares against.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "sprites" / "tests" / "fixtures" / "item_snapshot.json"
POKEAPI_PREFIX = "https://raw.githubusercontent.com/PokeAPI/sprites/"
PAGE_SIZE = 500


def get(base: str, path: str) -> dict:
    req = urllib.request.Request(base + path, headers={"User-Agent": "poketeamdex-snapshot"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.load(resp)


def fetch_items(base: str) -> dict[str, str | None]:
    """Every catalog item: name → sprite URL (None when it has none)."""
    items: dict[str, str | None] = {}
    page, pages = 1, 1
    while page <= pages:
        data = get(base, f"/items?page={page}&page_size={PAGE_SIZE}")
        pages = data["total_pages"]
        for item in data["items"]:
            items[item["name"]] = item.get("sprite") or None
        page += 1
    return dict(sorted(items.items()))


def overlaid(items: dict[str, str | None]) -> list[str]:
    """Items whose sprite isn't PokéAPI's: the sprite service overlay was on."""
    return [name for name, url in items.items() if url and not url.startswith(POKEAPI_PREFIX)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--backend", default="http://localhost:8009")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    base = args.backend.rstrip("/")

    items = fetch_items(base)
    bad = overlaid(items)
    if bad:
        print(f"error: {len(bad)} item sprite(s) aren't PokéAPI URLs (e.g. {bad[0]}: {items[bad[0]]}).\n"
              "The sprite service overlay is on: restart the backend with an empty SPRITE_SERVICE_URL.",
              file=sys.stderr)
        return 1

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"backend": base, "items": items}, indent=1, ensure_ascii=False) + "\n",
                        encoding="utf-8", newline="\n")
    with_sprite = sum(1 for url in items.values() if url)
    print(f"{len(items)} items ({with_sprite} with a sprite) -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
