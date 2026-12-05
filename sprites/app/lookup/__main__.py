"""Sprite lookup command line (#357).

    python -m app.lookup resolve xerneas --gen 5     # chosen file per SpriteUrlsFull field
    python -m app.lookup resolve xerneas --explain   # ...and the rule that chose it
    python -m app.lookup resolve --item leftovers --explain  # an item's chosen sprite (#417)
    python -m app.lookup resolve --misc ribbon/champion-ribbon --explain  # a misc entry's (#423)
    python -m app.lookup prefs export [FILE]         # database → YAML (stdout by default)
    python -m app.lookup prefs load [FILE]           # YAML → database (default: the repo's preferences.yaml)
    python -m app.lookup snapshot [-v]               # compare with the backend's URLs before #358
    python -m app.lookup snapshot --items [-v]       # what the item sprites change to (#422)

On the server: docker compose exec sprites python -m app.lookup ...
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from app.cli import echo, run_cli
from app.config import Settings
from app.index.db import connect, index_path
from app.lookup import prefs as prefs_mod
from app.lookup.chooser import Chooser
from app.lookup.item_chooser import DomainChooser, ItemChooser, MiscChooser
from app.lookup.item_snapshot import ItemReport, compare_items, item_summary
from app.lookup.snapshot import compare, summary


def main(argv: list[str] | None = None, settings: Settings | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.lookup", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p_res = sub.add_parser("resolve", help="chosen file per field for one Pokémon/form, or an item's or misc entry's")
    p_res.add_argument("key")
    what = p_res.add_mutually_exclusive_group()
    what.add_argument("--item", action="store_true", help="the key is an item name")
    what.add_argument("--misc", action="store_true", help="the key is a misc key: <category>/<name>")
    p_res.add_argument("--gen", type=int, choices=range(1, 10))
    p_res.add_argument("--explain", action="store_true", help="show the rule behind each choice")
    p_prefs = sub.add_parser("prefs", help="export or load the preferences")
    p_prefs.add_argument("action", choices=("export", "load"))
    p_prefs.add_argument("file", nargs="?", type=Path)
    p_snap = sub.add_parser("snapshot", help="compare with the backend's sprite URLs")
    p_snap.add_argument("--items", action="store_true",
                        help="the catalog's item sprites before #420 instead (tests/fixtures/item_snapshot.json)")
    p_snap.add_argument("-v", "--verbose", action="store_true", help="list every field, not just differences")
    args = parser.parse_args(argv)
    settings = settings or Settings()

    path = index_path(settings.data_dir)
    if not path.is_file():
        echo(f"error: no index at {path}; run: python -m app.index build", err=True)
        return 1
    conn = connect(path)
    if prefs_mod.ensure_seeded(conn):
        echo(f"preferences: seeded from {prefs_mod.DEFAULT_YAML.name}", err=True, level=logging.INFO)

    if args.command == "prefs":
        if args.action == "export":
            text = prefs_mod.to_yaml(prefs_mod.load(conn))
            if args.file:
                args.file.write_text(text, encoding="utf-8", newline="\n")
            else:
                sys.stdout.write(text)
            return 0
        source = args.file or prefs_mod.DEFAULT_YAML
        try:
            loaded = prefs_mod.from_yaml(source.read_text(encoding="utf-8"))
        except (OSError, prefs_mod.PreferenceError) as exc:
            echo(f"error: {source}: {exc}", err=True)
            return 1
        prefs_mod.save(conn, loaded)
        echo(f"preferences: loaded {source}")
        return 0

    if args.command == "resolve" and (args.item or args.misc):
        other: DomainChooser = (ItemChooser if args.item else MiscChooser)(conn, prefs_mod.load(conn))
        if not other.is_key(args.key):
            what = "an item name" if args.item else "a misc key (<category>/<name>)"
            echo(f"error: {args.key!r} is not {what}", err=True)
            return 1
        choice = other.choose(args.key)
        target = settings.file_url(choice.asset.file) if choice else "-"
        print(f"{'sprite':26} {target}" + (f"  [{choice.why}]" if args.explain and choice else ""))
        return 0

    if args.command == "snapshot" and args.items:
        conn.execute("BEGIN")  # one read snapshot: ~2,000 items' queries
        items = compare_items(ItemChooser(conn, prefs_mod.load(conn)))
        conn.rollback()
        for row in items.rows:
            if args.verbose or row.outcome in ItemReport.LISTED:
                print(row.line())
        print(item_summary(items))
        return 0 if items.ok else 1

    chooser = Chooser(conn, prefs_mod.load(conn))

    if args.command == "resolve":
        if not chooser.is_key(args.key):
            echo(f"error: {args.key!r} is not a PokéAPI Pokémon or form name", err=True)
            return 1
        for name, choice in chooser.choose(args.key, args.gen).items():
            target = settings.file_url(choice.asset.file) if choice else "-"
            print(f"{name:26} {target}" + (f"  [{choice.why}]" if args.explain and choice else ""))
        return 0

    if args.command == "snapshot":
        report = compare(chooser)
        for row in report.rows:
            if args.verbose or row.outcome == "differ":
                print(row.line())
        for key in sorted(set(report.missing_keys)):
            print(f"missing  {key}: not a key in the index")
        print(summary(report))
        return 0 if report.ok else 1

    return 2


if __name__ == "__main__":
    sys.exit(run_cli("python -m app.lookup", main))
