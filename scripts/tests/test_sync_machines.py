"""Unit tests for sync_machines.py (no network): build() over small CSV fixtures, and dump()."""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sync_machines import build, dump, type_in


def _rows(header: str, *lines: str) -> list[dict]:
    keys = header.split(",")
    return [dict(zip(keys, line.split(","))) for line in lines]


def _tables(**overrides) -> dict[str, list[dict]]:
    tables = {
        "types": _rows("id,identifier", "1,normal", "8,ghost", "16,dragon", "18,fairy", "10001,unknown"),
        "items": _rows("id,identifier",
                       "306,tm02", "307,tm03", "1288,tm00", "397,hm01", "1130,tr00", "1500,tm100"),
        "moves": _rows("id,identifier,type_id",
                       "13,razor-wind,1", "15,cut,1", "174,curse,8", "204,charm,18",
                       "337,dragon-claw,16", "5,mega-punch,1", "34,body-slam,1", "36,take-down,1"),
        # order is release order; ids are not (colosseum is id 12 but older than black-white, id 11)
        "version_groups": _rows("id,identifier,generation_id,order",
                                "1,red-blue,1,3", "3,gold-silver,2,5", "11,black-white,5,14",
                                "12,colosseum,3,12", "17,sun-moon,7,18", "20,sword-shield,8,21",
                                "25,scarlet-violet,9,27", "27,the-indigo-disk,9,29", "30,legends-za,9,30"),
        "move_changelog": _rows("move_id,changed_in_version_group_id,type_id,power",
                                "174,11,10001,",      # Curse was ??? before Black/White
                                "204,15,1,",          # Charm was Normal before X/Y (vg 15, not in fixture)
                                "13,3,,80"),          # a power change, not a type change
        "machines": _rows("machine_number,version_group_id,item_id,move_id",
                          "2,1,306,13",               # tm02 Razor Wind in Red/Blue
                          "2,30,306,337",             # tm02 Dragon Claw in Legends Z-A
                          "2,25,306,204",             # tm02 Charm in Scarlet/Violet
                          "2,27,306,204",             # ...and The Indigo Disk
                          "3,3,307,174",              # tm03 Curse in Gold/Silver (???)
                          "3,12,307,174",             # tm03 Curse in Colosseum (still ???)
                          "3,17,307,174",             # tm03 Curse in Sun/Moon (Ghost)
                          "0,20,1288,5",              # tm00, Sword/Shield only
                          "101,1,397,15",             # hm01: machine_number 101
                          "100,20,1130,34",           # tr00: machine_number 100
                          "100,25,1500,36"),          # tm100
    }
    vg15 = {"id": "15", "identifier": "x-y", "generation_id": "6", "order": "16"}
    tables["version_groups"].append(vg15)
    tables.update(overrides)
    return tables


@pytest.fixture(scope="module")
def data() -> dict:
    return build(_tables(), ref="abc123")


def test_source(data):
    assert data["source"] == {"repo": "PokeAPI/pokeapi", "sha": "abc123"}


def test_labels_come_from_item_names_not_machine_numbers(data):
    assert data["items"]["hm01"]["label"] == "HM01"
    assert data["items"]["tr00"]["label"] == "TR00"
    assert data["items"]["tm00"]["label"] == "TM00"
    assert data["items"]["tm100"]["label"] == "TM100"


def test_kind(data):
    assert [data["items"][i]["kind"] for i in ("tm02", "hm01", "tr00")] == ["tm", "hm", "tr"]


def test_machines_in_release_order(data):
    rows = data["items"]["tm02"]["machines"]
    assert [m["version_group"] for m in rows] == [
        "red-blue", "scarlet-violet", "the-indigo-disk", "legends-za"]
    assert rows[0] == {"version_group": "red-blue", "move": "razor-wind", "type": "normal"}
    assert rows[-1] == {"version_group": "legends-za", "move": "dragon-claw", "type": "dragon"}


def test_default_is_newest_version_group_including_dlc_order(data):
    assert data["items"]["tm02"]["default"] == "legends-za"     # newer than the-indigo-disk
    assert data["items"]["hm01"]["default"] == "red-blue"
    assert data["items"]["tm00"]["default"] == "sword-shield"


def test_first_gen(data):
    assert data["items"]["tm02"]["first_gen"] == 1
    assert data["items"]["tm03"]["first_gen"] == 2
    assert data["items"]["tm00"]["first_gen"] == 8
    assert data["items"]["tr00"]["first_gen"] == 8


def test_type_at_the_time_uses_release_order(data):
    curse = {m["version_group"]: m["type"] for m in data["items"]["tm03"]["machines"]}
    # Colosseum's id (12) is above Black/White's (11), but it is older: still ???.
    assert curse == {"gold-silver": "unknown", "colosseum": "unknown", "sun-moon": "ghost"}


def test_change_after_every_row_keeps_current_type(data):
    # Charm changed in X/Y; every Charm TM row is later, so it is Fairy.
    charm = [m for m in data["items"]["tm02"]["machines"] if m["move"] == "charm"]
    assert {m["type"] for m in charm} == {"fairy"}


def test_type_in_with_several_changes():
    history = {"9": [(5, "normal"), (14, "bug")]}
    assert type_in("9", 3, "dark", history) == "normal"
    assert type_in("9", 5, "dark", history) == "bug"
    assert type_in("9", 14, "dark", history) == "dark"


def test_moves_reverse_index(data):
    assert data["moves"]["charm"] == [
        {"version_group": "scarlet-violet", "item": "tm02"},
        {"version_group": "the-indigo-disk", "item": "tm02"},
    ]
    assert data["moves"]["cut"] == [{"version_group": "red-blue", "item": "hm01"}]


def test_version_groups_only_those_with_machines(data):
    assert "x-y" not in data["version_groups"]
    assert data["version_groups"]["legends-za"] == {"gen": 9, "order": 30}


def test_rejects_non_machine_item():
    tables = _tables(items=_rows("id,identifier", "306,potion"),
                     machines=_rows("machine_number,version_group_id,item_id,move_id", "2,1,306,13"))
    with pytest.raises(ValueError, match="potion"):
        build(tables)


def test_dump_round_trips_and_sorts(data):
    text = dump(data)
    assert json.loads(text) == data
    lines = text.splitlines()
    item_lines = [l.split('"')[1] for l in lines if l.startswith('  "') and '"label"' in l]
    assert item_lines == ["tm00", "tm02", "tm03", "tm100", "hm01", "tr00"]
    vg_lines = [l.split('"')[1] for l in lines if l.startswith('  "') and '"order"' in l]
    assert vg_lines[0] == "red-blue" and vg_lines[-1] == "legends-za"
    assert text.endswith("}\n")
