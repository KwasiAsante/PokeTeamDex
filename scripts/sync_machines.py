#!/usr/bin/env python3
"""
sync_machines.py: build shared/machines.json, the TM/HM/TR table (#521, part of #467).

PokéAPI keeps one item per machine number (``tm02``) and one machine per version
group: ``tm02`` is Charm (Fairy) in Scarlet/Violet and Dragon Claw (Dragon) in
Legends Z-A. Its REST API has no machine number and no type on ``/machine``, so
this script reads the same data from PokéAPI's CSVs instead, at a pinned commit:

    machines.csv        machine_number, version_group_id, item_id, move_id
    items.csv           item id -> identifier (tm02)
    moves.csv           move id -> identifier, current type
    types.csv           type id -> identifier (10001 is "unknown", i.e. ???)
    version_groups.csv  version group -> generation, release order
    move_changelog.csv  a move's type before the version group it changed in

Output (see docs/investigation/467-machine-items.md §4.1):

    source          the PokéAPI repo and commit read
    version_groups  {vg: {gen, order}} for every version group with machines
    items           {item: {label, kind, first_gen, default, machines: [{version_group, move, type}]}}
                    machines in release order; ``type`` is the move's type in that game;
                    ``default`` is the newest version group that has the item
    moves           {move: [{version_group, item}]}, the reverse index

Usage:
    pip install -r scripts/requirements.txt
    python scripts/sync_machines.py                 # regenerate shared/machines.json
    python scripts/sync_machines.py --check         # exit 1 if the committed file is stale
    python scripts/sync_machines.py --ref <sha>     # read another PokéAPI commit
"""

import argparse
import csv
import io
import json
import os
import re
import sys

try:
    import requests
except ImportError:
    sys.exit("Install dependencies first:  pip install -r scripts/requirements.txt")

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

REPO = "PokeAPI/pokeapi"
# Pinned so a rerun only changes the file when this SHA is bumped on purpose.
SHA = "5787c890a4d0650e4c624bf1d17e5e7286b4500c"
CSV_DIR = "data/v2/csv"
TABLES = ("machines", "items", "moves", "types", "version_groups", "move_changelog")
OUT_PATH = os.path.join(os.path.dirname(__file__), "..", "shared", "machines.json")

# tm02 -> ("tm", "02"). HMs and Sword/Shield TRs have internal machine numbers
# (101+, 100-199), so the label comes from the item name, never machine_number.
_MACHINE_ITEM = re.compile(r"(tm|hm|tr)(\d+)")


# ---------------------------------------------------------------------------
# Fetch
# ---------------------------------------------------------------------------

def fetch_table(name: str, ref: str) -> list[dict]:
    url = f"https://raw.githubusercontent.com/{REPO}/{ref}/{CSV_DIR}/{name}.csv"
    print(f"  GET {url}", file=sys.stderr)
    r = requests.get(url, timeout=60)
    r.raise_for_status()
    return list(csv.DictReader(io.StringIO(r.content.decode("utf-8"))))


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------

def _type_history(changelog: list[dict], vg_order: dict[str, int],
                  types: dict[str, str]) -> dict[str, list[tuple[int, str]]]:
    """move_id -> [(order of the version group it changed in, type before it)], oldest change first."""
    history: dict[str, list[tuple[int, str]]] = {}
    for row in changelog:
        if not row.get("type_id"):
            continue  # a power/PP/accuracy change, not a type change
        history.setdefault(row["move_id"], []).append(
            (vg_order[row["changed_in_version_group_id"]], types[row["type_id"]])
        )
    for changes in history.values():
        changes.sort()
    return history


def type_in(move_id: str, order: int, current: str,
            history: dict[str, list[tuple[int, str]]]) -> str:
    """The move's type in the version group with this release order.

    Each changelog row gives the type a move had *before* that version group, so
    the first change at or after ``order`` holds the type at the time.
    """
    for changed_at, before in history.get(move_id, ()):
        if order < changed_at:
            return before
    return current


def build(tables: dict[str, list[dict]], ref: str = SHA) -> dict:
    """Turn the PokéAPI CSV rows into the machines.json structure."""
    types = {r["id"]: r["identifier"] for r in tables["types"]}
    items = {r["id"]: r["identifier"] for r in tables["items"]}
    moves = {r["id"]: (r["identifier"], types[r["type_id"]]) for r in tables["moves"]}
    vgs = {
        r["id"]: {"name": r["identifier"], "gen": int(r["generation_id"]), "order": int(r["order"])}
        for r in tables["version_groups"]
    }
    history = _type_history(tables["move_changelog"], {k: v["order"] for k, v in vgs.items()}, types)

    out_items: dict[str, dict] = {}
    out_moves: dict[str, list[dict]] = {}
    used_vgs: dict[str, dict] = {}

    for row in tables["machines"]:
        item = items[row["item_id"]]
        kind = _MACHINE_ITEM.fullmatch(item)
        if not kind:
            raise ValueError(f"machine item {item!r} is not tmNN/hmNN/trNN")
        vg = vgs[row["version_group_id"]]
        move, current = moves[row["move_id"]]
        used_vgs[vg["name"]] = {"gen": vg["gen"], "order": vg["order"]}

        entry = out_items.setdefault(item, {
            "label": item.upper(),
            "kind": kind.group(1),
            "machines": [],
        })
        entry["machines"].append({
            "version_group": vg["name"],
            "move": move,
            "type": type_in(row["move_id"], vg["order"], current, history),
        })
        out_moves.setdefault(move, []).append({"version_group": vg["name"], "item": item})

    order = {name: v["order"] for name, v in used_vgs.items()}
    for item, entry in out_items.items():
        machines = sorted(entry["machines"], key=lambda m: order[m["version_group"]])
        out_items[item] = {
            "label": entry["label"],
            "kind": entry["kind"],
            "first_gen": min(used_vgs[m["version_group"]]["gen"] for m in machines),
            "default": machines[-1]["version_group"],
            "machines": machines,
        }
    for rows in out_moves.values():
        rows.sort(key=lambda m: (order[m["version_group"]], m["item"]))

    return {
        "source": {"repo": REPO, "sha": ref},
        "version_groups": used_vgs,
        "items": out_items,
        "moves": out_moves,
    }


def dump(data: dict) -> str:
    """Pretty top level, one version group / item / move per line: readable diffs."""
    def compact(v) -> str:
        return json.dumps(v, ensure_ascii=False, separators=(",", ":"))

    def section(name: str, values: dict, key=None) -> str:
        keys = sorted(values, key=key)
        lines = ",\n".join(f"  {compact(k)}:{compact(values[k])}" for k in keys)
        return f' {compact(name)}:{{\n{lines}\n }}'

    vgs = data["version_groups"]
    return "{\n" + ",\n".join([
        f' "source":{compact(data["source"])}',
        section("version_groups", vgs, key=lambda k: vgs[k]["order"]),
        section("items", data["items"], key=_item_sort_key),
        section("moves", data["moves"]),
    ]) + "\n}\n"


def _item_sort_key(item: str) -> tuple[str, int]:
    """tm02 before tm10 before tm100; then hm, then tr."""
    m = _MACHINE_ITEM.fullmatch(item)
    return ({"tm": "0", "hm": "1", "tr": "2"}[m.group(1)], int(m.group(2)))


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.strip().split("\n\n")[0])
    parser.add_argument("--check", action="store_true",
                        help="exit 1 if the committed file differs from a fresh build")
    parser.add_argument("--ref", default=SHA, help="PokéAPI commit to read (default: the pinned SHA)")
    args = parser.parse_args()

    data = build({name: fetch_table(name, args.ref) for name in TABLES}, args.ref)
    text = dump(data)

    kinds: dict[str, int] = {}
    for entry in data["items"].values():
        kinds[entry["kind"]] = kinds.get(entry["kind"], 0) + 1
    rows = sum(len(e["machines"]) for e in data["items"].values())
    print(f"{len(data['items'])} machine items ({', '.join(f'{k}={v}' for k, v in sorted(kinds.items()))}), "
          f"{rows} machines, {len(data['version_groups'])} version groups, "
          f"{len(data['moves'])} moves", file=sys.stderr)

    if args.check:
        try:
            current = open(OUT_PATH, encoding="utf-8").read()
        except FileNotFoundError:
            current = ""
        if current != text:
            sys.exit(f"{os.path.normpath(OUT_PATH)} is stale: re-run scripts/sync_machines.py")
        print("machines.json is up to date.", file=sys.stderr)
        return

    with open(OUT_PATH, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(f"Wrote {os.path.normpath(OUT_PATH)}", file=sys.stderr)


if __name__ == "__main__":
    main()
