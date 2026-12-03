from datetime import datetime

from sqlalchemy import DateTime, Integer, SmallInteger, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class PokemonResolved(Base):
    """Cache of GET /pokemon/{name_or_id}/resolved: the full response (every
    section expanded) per Pokémon and gen; requests trim it to their
    ``includes``. Evicted with DELETE /admin/cache/pokemon, which the sprite
    service calls after a preference change."""

    __tablename__ = "pokemon_resolved"

    pokemon_id: Mapped[int] = mapped_column(Integer, primary_key=True)   # PokéAPI Pokémon ID
    gen: Mapped[int] = mapped_column(SmallInteger, primary_key=True, default=9)  # 9 when none was asked
    data: Mapped[dict] = mapped_column(JSONB(astext_type=Text()))        # PokemonResolvedResponse as JSON
    resolved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ttl_days: Mapped[int] = mapped_column(Integer, default=7)            # stale after resolved_at + ttl_days
