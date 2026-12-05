"""
misc.py — Schemas for /misc (#424): ribbons, marks, origin marks, type icons and
the other PokeSprite misc art, as the sprite service's /v1/misc returns them
(minus its admin-only `why`).
"""

from pydantic import BaseModel, Field

# The sprite service's categories, for the /docs dropdown. Schema-only: a
# category the service adds later still works when typed into a request.
MISC_CATEGORIES = ["ribbon", "mark", "origin-mark", "special-attribute", "type", "type-logo", "body-style", "seal"]


class MiscCategory(BaseModel):
    """A misc category and how many entries it has."""

    category: str = Field(description="Category name as used in URLs and keys.", examples=["ribbon"])
    count: int = Field(description="Entries in the category.", examples=[112])


class MiscCategoriesResponse(BaseModel):
    """Every misc category the sprite service has."""

    categories: list[MiscCategory]


class MiscEntry(BaseModel):
    """One misc entry (a ribbon, a mark, a type icon…) and its images."""

    key: str = Field(description="'<category>/<name>'.", examples=["ribbon/champion-ribbon"])
    category: str = Field(examples=["ribbon"])
    name: str = Field(description="English name.", examples=["Champion Ribbon"])
    names: dict[str, str | None] = Field(
        default_factory=dict,
        description="'eng', 'jpn' and 'jpn_ro' (Japanese romanised; may be null).",
        examples=[{"eng": "Champion Ribbon", "jpn": "チャンプリボン", "jpn_ro": "Champ Ribbon"}],
    )
    description: str | None = Field(default=None, description="English description, where known.")
    origin_gen: int | None = Field(default=None, description="Generation the entry first appeared in, where known.")
    extra: dict = Field(
        default_factory=dict,
        description="The category's other fields, as the sprite service gives them: a mark's 'id' and "
                    "'title', a type logo's 'colors', 'attributes'…",
    )
    sprite: str | None = Field(
        default=None,
        description="The sprite service's chosen image (admin pins included); null when it has none.",
        examples=["https://sprites.poketeamdex.duckdns.org/files/pokesprite/c5aaa610ff2a/misc/ribbon/gen8/champion-ribbon.png"],
    )
    variants: dict[str, str] = Field(
        default_factory=dict,
        description="Every image the entry has, by variant → URL ('gen-8', 'gen-4', 'home', 'gen-4/shadow'; "
                    "custom art as 'custom[/<label>]'), for showing one the rules don't choose.",
    )


class MiscCategoryResponse(BaseModel):
    """Entries of one category (all of them, or those matching `q`)."""

    category: str = Field(examples=["ribbon"])
    count: int = Field(description="Entries returned.")
    entries: list[MiscEntry]
