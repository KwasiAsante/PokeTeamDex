from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, Field


def _coerce_to_list(v: object) -> object:
    """Smogon sometimes sends a bare string where a list is expected (e.g.
    teratypes: "Fire" instead of ["Fire"]).  Wrap it so Pydantic validation
    passes without raising."""
    if isinstance(v, str):
        return [v]
    return v


_StrOrList = Annotated[list[str] | None, BeforeValidator(_coerce_to_list)]

_LEARN_METHODS = "'level-up', 'machine', 'egg', 'tutor' or 'event'"


class AbilityInfo(BaseModel):
    """One of a Pokémon's abilities."""

    name: str = Field(description="PokéAPI ability name, e.g. 'blaze'.")
    is_hidden: bool = Field(description="True for the hidden ability.")
    slot: int = Field(description="1 or 2 for regular abilities, 3 for the hidden one.")


class MoveLearnDetail(BaseModel):
    """How a Pokémon learns a move in one version group."""

    version_group: str = Field(description="PokéAPI version-group name, e.g. 'scarlet-violet'.")
    method: str = Field(description=f"Learn method: {_LEARN_METHODS}.")
    level: int | None = Field(description="Level learned at; null for every method except level-up.")
    via_prevo: bool = Field(default=False, description="True when the move is inherited from a pre-evolution.")
    prevo: str | None = Field(default=None, description="Showdown ID of the pre-evolution that teaches it.")
    machine: str | None = Field(
        default=None,
        description="For method 'machine': the TM/HM/TR item that teaches it in this version group, e.g. 'tm24' "
                    "(its label and disc are on /items/{name}). Null for other methods and for Showdown "
                    "supplement rows.")


class MoveSummary(BaseModel):
    """A move and every way the Pokémon learns it."""

    name: str = Field(description="PokéAPI move name, e.g. 'flamethrower'.")
    learn_details: list[MoveLearnDetail] = Field(description="One per version group and method.")


class FlavorTextEntry(BaseModel):
    """One Pokédex entry."""

    text: str = Field(description="The entry's text.")
    language: str = Field(description="PokéAPI language code, e.g. 'en'.")
    version: str = Field(description="PokéAPI game version name, e.g. 'scarlet'.")


class MovesResponse(BaseModel):
    """A Pokémon's moves, grouped by generation."""

    pokemon_id: int = Field(description="PokéAPI Pokémon ID.")
    name: str = Field(description="PokéAPI Pokémon name.")
    gen: int | None = Field(default=None, description="Generation the moves were filtered to; null = every gen.")
    moves: dict[int, list[MoveSummary]] = Field(
        description="Keyed by generation; a single key when `gen` is given.")


class FlavorTextResponse(BaseModel):
    """A Pokémon's Pokédex entries."""

    pokemon_id: int = Field(description="PokéAPI Pokémon ID.")
    name: str = Field(description="PokéAPI Pokémon name.")
    flavor_text_entries: list[FlavorTextEntry] = Field(description="One per game and language.")


class EventMove(BaseModel):
    """A move absent from PokéAPI's learnset that Showdown's data supplies.

    Covers event distributions (S), but also egg moves (E) and tutor moves (T)
    that PokéAPI is missing for older generations.
    """

    name: str
    display_name: str
    generations: list[int]
    methods: list[str] = Field(description="e.g. ['event'], ['egg'], ['tutor'], ['level', 'event'].")
    via_prevo: bool = Field(default=False, description="True when the move is inherited from a pre-evolution.")
    prevo: str | None = Field(default=None, description="Showdown ID of the pre-evolution that teaches it.")


class SmogonSet(BaseModel):
    """One competitive set from Smogon (pkmn.github.io/smogon).

    Arrays in moves/ability/item/nature/evs represent slash options
    (e.g. ["Calm Mind", ["Moonblast", "Flamethrower"]] means the set
    can run Moonblast OR Flamethrower in that slot).
    """

    moves: list[str | list[str]] = Field(description="Move slots; a list in a slot means 'any of these'.")
    ability: str | list[str] | None = Field(default=None, description="Ability, or the options.")
    item: str | list[str] | None = Field(default=None, description="Held item, or the options.")
    nature: str | list[str] | None = Field(default=None, description="Nature, or the options.")
    evs: dict[str, int] | list[dict[str, int]] | None = Field(
        default=None, description="Stat → EVs, e.g. {'spa': 252, 'spe': 252, 'hp': 4}.")
    ivs: dict[str, int] | None = Field(default=None, description="Stat → IV.")
    teratypes: _StrOrList = Field(default=None, description="Tera Type options (gen 9).")
    level: int | list[int] | None = Field(default=None, description="Level, where the format sets one.")
    description: str | None = Field(default=None, description="Smogon's write-up of the set.")


class SmogonFormatData(BaseModel):
    """One competitive format's data from Smogon.

    Slim (default / no `includes=smogon`): format_id only — no sets.
    Full (`?includes=smogon` or /pokemon/smogon/{id}): sets populated.
    """

    format_id: str = Field(description="Smogon format, e.g. 'gen9ou'.")
    sets: dict[str, SmogonSet] | None = Field(
        default=None, description="Set name → set; null in the slim response.")


class SpriteUrls(BaseModel):
    """Slim sprite set."""

    official_artwork: str | None = Field(default=None, description="Official artwork URL.")
    home: str | None = Field(default=None, description="Pokémon HOME render URL.")


class SpriteUrlsFull(BaseModel):
    """Every image URL for a Pokémon or form, chosen by the sprite service
    (admin pins included). Null when no file exists for that field."""

    official_artwork: str | None = Field(default=None, description="Official artwork.")
    official_artwork_shiny: str | None = Field(default=None, description="Shiny official artwork.")
    official_artwork_female: str | None = Field(default=None, description="Female official artwork.")
    official_artwork_female_shiny: str | None = Field(default=None, description="Shiny female official artwork.")
    home: str | None = Field(default=None, description="Pokémon HOME render.")
    home_shiny: str | None = Field(default=None, description="Shiny HOME render.")
    home_female: str | None = Field(
        default=None, description="HOME render of the female; also the artwork for a female form entry.")
    home_female_shiny: str | None = Field(default=None, description="Shiny female HOME render.")
    game_front: str | None = Field(
        default=None, description="In-game front sprite for the requested gen; the plain front sprite without one.")
    game_front_shiny: str | None = Field(default=None, description="Shiny in-game front sprite.")
    game_front_female: str | None = Field(default=None, description="Female in-game front sprite.")
    game_front_female_shiny: str | None = Field(default=None, description="Shiny female in-game front sprite.")
    icon: str | None = Field(
        default=None, description="Box icon (gen 8/7 style); the plain front sprite for gen ≤ 6.")
    icon_shiny: str | None = Field(default=None, description="Shiny box icon, else game_front_shiny (#334).")
    icon_female: str | None = Field(default=None, description="Female box icon (#334).")
    icon_female_shiny: str | None = Field(default=None, description="Shiny female box icon, else null (#334).")


class VarietyData(BaseModel):
    """A species variant with its own /pokemon resource (Mega, regional, Gmax, etc.).

    Slim (default): name, pokemon_id, is_default, resolved_url.
    Full (`?includes=varieties`): adds types, base_stats, abilities, sprite_urls.

    resolved_url is always present — it points to the variety's own resolved
    endpoint so the client can fetch full data without knowing the numeric ID.
    """

    name: str = Field(description="PokéAPI Pokémon name, e.g. 'charizard-mega-x'.")
    pokemon_id: int = Field(description="PokéAPI Pokémon ID, e.g. 10034.")
    is_default: bool = Field(description="True for the species' default Pokémon.")
    resolved_url: str | None = Field(
        default=None, description="Absolute URL of /pokemon/{pokemon_id}/resolved (null in stale cached rows).")
    types: list[str] | None = Field(default=None, description="Gen-accurate types; full response only.")
    base_stats: dict[str, int] | None = Field(default=None, description="Stat name → base value.")
    abilities: dict[str, str] | None = Field(
        default=None, description="Showdown format: slot ('0', '1', 'H' hidden, 'S' special) → ability name.")
    sprite_urls: SpriteUrlsFull | None = Field(default=None, description="Full response only.")
    # Form classification flags
    is_mega: bool = Field(default=False, description="A Mega Evolution (or Primal Reversion).")
    is_battle_only: bool = Field(default=False, description="Only exists during battle (Megas, Zen Mode, …).")
    is_gmax: bool = Field(default=False, description="A Gigantamax form.")
    # Trigger for activating this variety (at most one is non-null per variety)
    associated_item: str | None = Field(default=None, description="Item that triggers it, e.g. 'charizardite-x'.")
    associated_move: str | None = Field(default=None, description="Move that triggers it, e.g. 'dragon-ascent'.")
    associated_ability: str | None = Field(
        default=None, description="Ability that triggers it, e.g. 'stance-change'.")


class FormData(BaseModel):
    """A cosmetic form-entry variant — no separate /pokemon resource.
    Same types/stats/abilities as the base; only sprites differ.

    Slim (default): name + front_sprite_url (constructed without an API call).
    Full (`?includes=forms`): adds the complete sprite_urls set.

    front_sprite_url is always present so the client can render a form chip
    without requesting the full forms endpoint.
    """

    name: str = Field(description="PokéAPI form name, e.g. 'shellos-east'.")
    form_id: int | None = Field(default=None, description="PokéAPI form ID.")
    is_default: bool = Field(default=False, description="True for the Pokémon's default form.")
    front_sprite_url: str | None = Field(default=None, description="Front sprite; always set.")
    sprite_urls: SpriteUrlsFull | None = Field(default=None, description="Full response only.")


class SmogonResponse(BaseModel):
    """Full Smogon analyses for a single Pokémon, across all loaded formats.

    gen is null when no generation filter was applied (all formats returned).
    """

    pokemon_id: int = Field(description="PokéAPI Pokémon ID.")
    gen: int | None = Field(description="null = every generation; else the gen filtered to.")
    name: str = Field(description="PokéAPI Pokémon name.")
    smogon_analyses: list[SmogonFormatData] | None = Field(
        description="null while the background load runs (~15 s after a cold start).")


class VarietiesResponse(BaseModel):
    """All non-default varieties of a base Pokémon species, always fully expanded."""

    pokemon_id: int = Field(description="PokéAPI ID of the Pokémon asked for.")
    gen: int = Field(description="Generation the data was resolved for.")
    name: str = Field(description="PokéAPI name of the Pokémon asked for.")
    varieties: list[VarietyData] = Field(description="Every non-default variety, fully expanded.")


class FormsResponse(BaseModel):
    """All cosmetic form-entries of a base Pokémon, always fully expanded with sprites."""

    pokemon_id: int = Field(description="PokéAPI ID of the Pokémon asked for.")
    gen: int = Field(description="Generation the data was resolved for.")
    name: str = Field(description="PokéAPI name of the Pokémon asked for.")
    forms: list[FormData] = Field(description="Every cosmetic form entry, with sprites.")


class PokemonResolvedResponse(BaseModel):
    """Aggregated Pokémon data from PokéAPI + Showdown + Smogon.

    `gen` reflects the generation the data was resolved for.
    `types` and `base_stats` are gen-accurate (e.g. Clefairy is Normal in gen ≤ 5).
    Supplement moves (event distributions, egg/tutor moves missing from PokéAPI)
    are merged directly into `moves` per gen rather than stored separately.
    `smogon_analyses` is null while the background load is in progress or when
    no Smogon data exists for this Pokémon.
    `varieties` and `forms` are slim by default; use `?includes=varieties,forms`
    for full embedded data.
    """

    pokemon_id: int = Field(description="PokéAPI Pokémon ID, e.g. 6 or 10034.")
    gen: int = Field(description="Generation the data was resolved for (9 when none was asked).")
    name: str = Field(description="PokéAPI Pokémon name, e.g. 'charizard-mega-x'.")
    # pokemon detail
    types: list[str] = Field(description="Gen-accurate types, e.g. ['fire', 'flying'].")
    base_stats: dict[str, int] = Field(description="Gen-accurate stat name → base value.")
    abilities: list[AbilityInfo] = Field(description="Regular and hidden abilities, by slot.")
    height: int = Field(default=0, description="In decimetres.")
    weight: int = Field(default=0, description="In hectograms.")
    base_experience: int | None = Field(default=None, description="Experience given when defeated.")
    species_name: str | None = Field(default=None, description="PokéAPI species name, e.g. 'wormadam'.")
    form_names: list[str] = Field(default=[], description="Reserved; not currently populated.")
    moves: dict[int, list[MoveSummary]] = Field(
        default={}, description="Keyed by gen. Empty unless `includes=moves`; see `moves_url`.")
    moves_url: str | None = Field(default=None, description="Absolute URL of /pokemon/moves/{pokemon_id}.")
    smogon_analyses: list[SmogonFormatData] | None = Field(
        description="Slim (format IDs only) unless `includes=smogon`; null while loading or when there is none.")
    smogon_url: str | None = Field(default=None, description="Absolute URL of /pokemon/smogon/{pokemon_id}.")
    varieties: list[VarietyData] = Field(description="Slim unless `includes=varieties`.")
    varieties_url: str | None = Field(default=None, description="Absolute URL of /pokemon/varieties/{pokemon_id}.")
    forms: list[FormData] = Field(description="Slim unless `includes=forms`.")
    forms_url: str | None = Field(default=None, description="Absolute URL of /pokemon/forms/{pokemon_id}.")
    sprite_urls: SpriteUrlsFull
    resolved_at: datetime = Field(description="When this data was resolved (cached for 7 days).")
    # species detail
    genus: str | None = Field(default=None, description="e.g. 'Flame Pokémon'.")
    generation_name: str = Field(default="generation-ix", description="Generation the species was introduced in.")
    gender_rate: int | None = Field(
        default=None, description="Chance of being female in eighths; -1 for genderless.")
    capture_rate: int | None = Field(default=None, description="0–255; higher is easier to catch.")
    base_happiness: int | None = Field(default=None, description="Friendship when caught (0–255).")
    hatch_counter: int | None = Field(default=None, description="Egg cycles to hatch.")
    growth_rate: str | None = Field(default=None, description="PokéAPI growth rate, e.g. 'medium-slow'.")
    egg_groups: list[str] = Field(default=[], description="PokéAPI egg group names.")
    flavor_text_entries: list[FlavorTextEntry] = Field(
        default=[], description="Empty unless `includes=flavor`; see `flavor_text_url`.")
    flavor_text_url: str | None = Field(
        default=None, description="Absolute URL of /pokemon/flavor-text/{pokemon_id}.")
    is_baby: bool = Field(default=False, description="A baby Pokémon (e.g. Pichu).")
    is_legendary: bool = Field(default=False, description="A Legendary Pokémon.")
    is_mythical: bool = Field(default=False, description="A Mythical Pokémon.")
    # Form classification flags (mirrors VarietyData fields for variety pokemon)
    is_mega: bool = Field(default=False, description="A Mega Evolution (or Primal Reversion).")
    is_battle_only: bool = Field(default=False, description="Only exists during battle (Megas, Zen Mode, …).")
    is_gmax: bool = Field(default=False, description="A Gigantamax form.")
    associated_item: str | None = Field(default=None, description="Item that triggers this form, if any.")
    associated_move: str | None = Field(default=None, description="Move that triggers this form, if any.")
    associated_ability: str | None = Field(default=None, description="Ability that triggers this form, if any.")
    evolution_chain_id: int | None = Field(default=None, description="PokéAPI evolution-chain ID.")
