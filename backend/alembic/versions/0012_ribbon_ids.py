"""ribbon IDs: the pre-#490 IDs → today's, retired ones dropped (#491)

Rewrites team_slots.ribbons and pokemon_instances.inherited_ribbons. The
maps are a frozen copy of shared/ribbons.json's legacyIds / retiredIds
(tests/test_ribbon_ids.py checks they match). updated_at is left alone: the
app migrates its own copy (Drift schema 14), so nothing needs to re-sync.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-05

"""
import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: Union[str, None] = "0011"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

LEGACY = {
    "champion": "champion-ribbon",
    "sinnoh-champ": "sinnoh-champion-ribbon",
    "kalos-champ": "kalos-champion-ribbon",
    "alola-champ": "alola-champion-ribbon",
    "galar-champ": "galar-champion-ribbon",
    "regional-champ": "regional-champion-ribbon",
    "national-champ": "national-champion-ribbon",
    "world-champ": "world-champion-ribbon",
    "battle-champ": "battle-champion-ribbon",
    "bf-ability": "ability-ribbon",
    "bf-great-ability": "great-ability-ribbon",
    "bf-double": "double-ability-ribbon",
    "bf-multi": "multi-ability-ribbon",
    "bf-pair": "pair-ability-ribbon",
    "bf-world": "world-ability-ribbon",
    "btree-normal": "battle-tree-great-ribbon",
    "btree-master": "battle-tree-master-ribbon",
    "legend": "legend-ribbon",
    "contest-memory": "contest-memory-ribbon",
    "effort": "effort-ribbon",
    "best-friend": "best-friends-ribbon",
    "footprint": "footprint-ribbon",
    "alert": "alert-ribbon",
    "shock": "shock-ribbon",
    "downcast": "downcast-ribbon",
    "careless": "careless-ribbon",
    "relax": "relax-ribbon",
    "snooze": "snooze-ribbon",
    "smile": "smile-ribbon",
    "royal": "royal-ribbon",
    "gorgeous": "gorgeous-ribbon",
    "gorgeous-royal": "gorgeous-royal-ribbon",
    "classic": "classic-ribbon",
    "premier": "premier-ribbon",
    "birthday": "birthday-ribbon",
    "special": "special-ribbon",
    "souvenir": "souvenir-ribbon",
    "wishing": "wishing-ribbon",
    "country": "country-ribbon",
    "national": "national-ribbon",
    "earth": "earth-ribbon",
    "world": "world-ribbon",
    "event": "event-ribbon",
    "twinkling-star": "twinkling-star-ribbon",
    "master-rank": "master-rank-ribbon",
    "cool-normal": "cool-ribbon-hoenn",
    "cool-great": "cool-ribbon-super-hoenn",
    "cool-ultra": "cool-ribbon-hyper-hoenn",
    "cool-master": "cool-ribbon-master-hoenn",
    "beautiful-normal": "beauty-ribbon-hoenn",
    "beautiful-great": "beauty-ribbon-super-hoenn",
    "beautiful-ultra": "beauty-ribbon-hyper-hoenn",
    "beautiful-master": "beauty-ribbon-master-hoenn",
    "cute-normal": "cute-ribbon-hoenn",
    "cute-great": "cute-ribbon-super-hoenn",
    "cute-ultra": "cute-ribbon-hyper-hoenn",
    "cute-master": "cute-ribbon-master-hoenn",
    "clever-normal": "smart-ribbon-hoenn",
    "clever-great": "smart-ribbon-super-hoenn",
    "clever-ultra": "smart-ribbon-hyper-hoenn",
    "clever-master": "smart-ribbon-master-hoenn",
    "tough-normal": "tough-ribbon-hoenn",
    "tough-great": "tough-ribbon-super-hoenn",
    "tough-ultra": "tough-ribbon-hyper-hoenn",
    "tough-master": "tough-ribbon-master-hoenn",
}

RETIRED = {
    "bt-normal",
    "bt-great",
    "bt-ultra",
    "bt-master",
    "btree-super",
    "festival",
    "once-in-day",
    "count-50",
    "count-100",
    "count-1000",
    "count-2000",
    "count-5000",
    "count-10000",
    "count-25000",
    "count-50000",
    "count-75000",
    "count-100000",
}

_COLUMNS = (("team_slots", "ribbons"), ("pokemon_instances", "inherited_ribbons"))


def fix(value):
    """The stored text with today's IDs; unchanged when nothing changes or it
    isn't a JSON list of strings."""
    try:
        ids = json.loads(value)
    except ValueError:
        return value
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
        return value
    out = []
    for i in ids:
        if i in RETIRED:
            continue
        i = LEGACY.get(i, i)
        if i not in out:
            out.append(i)
    return value if out == ids else json.dumps(out, separators=(",", ":"))


def upgrade() -> None:
    conn = op.get_bind()
    for table, column in _COLUMNS:
        rows = conn.execute(sa.text(f"SELECT id, {column} FROM {table} WHERE {column} IS NOT NULL")).all()
        for row_id, value in rows:
            new = fix(value)
            if new != value:
                conn.execute(sa.text(f"UPDATE {table} SET {column} = :v WHERE id = :id"),
                             {"v": new, "id": row_id})


def downgrade() -> None:
    # The old IDs aren't kept; the new ones are what today's app reads.
    pass
