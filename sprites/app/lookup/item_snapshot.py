"""What the backend's item sprites change to when it switches to the sprite
service (#420, #422).

``tests/fixtures/item_snapshot.json`` holds every catalog item's sprite URL
before #420 (``scripts/capture_item_sprite_snapshot.py``). Each URL is mapped
to the indexed file it names (same source and path, any host) and compared
with the item chooser's pick.

Outcomes per item:
    same       the same file (only the host differs)
    pokesprite now PokeSprite's box-sized icon: the intended default
    changed    another file (a pin, custom art, another PokéAPI file): listed
    filled     the catalog had no sprite; the chooser has a file
    lost       the catalog had a sprite; the chooser has none. Must be 0
    none       neither has one
    unknown    not an item key in the index; the backend keeps the catalog's URL
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from app.lookup.item_chooser import ItemChooser
from app.lookup.snapshot import upstream_file

SNAPSHOT = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "item_snapshot.json"


@dataclass
class ItemRow:
    outcome: str
    key: str
    before: str | None  # "source/path", or the URL when it isn't an upstream file
    after: str | None
    why: str = ""

    def line(self) -> str:
        return (f"{self.outcome:10} {self.key}: catalog {self.before or '-'} | chooser {self.after or '-'}"
                + (f"  [{self.why}]" if self.why else ""))


@dataclass
class ItemReport:
    rows: list[ItemRow] = field(default_factory=list)

    OUTCOMES = ("same", "pokesprite", "changed", "filled", "lost", "none", "unknown")
    LISTED = ("changed", "filled", "lost", "unknown")  # printed without -v

    @property
    def counts(self) -> Counter:
        return Counter(r.outcome for r in self.rows)

    @property
    def ok(self) -> bool:
        return not self.counts["lost"]


def compare_items(chooser: ItemChooser, snapshot: Path = SNAPSHOT) -> ItemReport:
    items: dict[str, str | None] = json.loads(snapshot.read_text(encoding="utf-8"))["items"]
    report = ItemReport()
    every = chooser.all_assets()  # one query, not one per item
    for key, url in items.items():
        target = upstream_file(url) if url else None
        before = f"{target[0]}/{target[1]}" if target else url
        if not chooser.is_key(key):
            report.rows.append(ItemRow("unknown", key, before, None))
            continue
        choice = chooser.choose(key, every.get(chooser.canonical(key), []))
        after = f"{choice.asset.source}/{choice.asset.path}" if choice else None
        if before is None:
            outcome = "filled" if after else "none"
        elif after is None:
            outcome = "lost"
        elif after == before:
            outcome = "same"
        elif choice.asset.source == "pokesprite" and choice.why != "pin":
            outcome = "pokesprite"
        else:
            outcome = "changed"
        report.rows.append(ItemRow(outcome, key, before, after, choice.why if choice else ""))
    return report


def item_summary(report: ItemReport) -> str:
    c = report.counts
    return f"{len(report.rows)} items: " + ", ".join(f"{c[o]} {o}" for o in ItemReport.OUTCOMES)
