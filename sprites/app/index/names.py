"""PokéAPI's Pokémon and form names: the keys every indexed file maps to (#356).

Read from PokéAPI's own CSV data (the ``pokeapi-data`` source imports
``data/v2/csv/{pokemon_species,pokemon,pokemon_forms}.csv`` from
PokeAPI/pokeapi), so the index never calls the live API and a build can be
repeated exactly.

A **key** is a PokéAPI Pokémon name (``giratina-origin``, ``indeedee-female``,
``garchomp-mega-z``) or form name (``shellos-east``, ``unown-b``,
``xerneas-active``), the same names the app and backend use. Pokémon IDs and
form IDs are separate numbering schemes: Pokémon 10034 is Charizard-Mega-X,
form 10034 is Burmy-Sandy.

A Pokémon's **default form** is the same Pokémon, so when its name differs
(``unown-a``, ``burmy-plant``, ``shellos-west``; 26 species) it is an
**alias** of the Pokémon's key (#390): files and preferences live under
``unown``, the key the backend asks for. The default form is the one whose
form id is the Pokémon's id; PokéAPI's ``is_default`` flag only decides for
varieties (which have no such form), because it disagrees for Xerneas: the
flag says Neutral, but form 716 is Active, as in the app.

A Pokémon PokéAPI gives forms it doesn't have (Mothim's cloaks, Scatterbug's
and Spewpa's patterns: ``noCosmeticFormsPokemon`` in
``shared/pokemon_registry.json``, the list the app uses too) owns every one of
those names: all are aliases of it.
"""

from __future__ import annotations

import csv
import json
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

CSV_DIR = "data/v2/csv"
CSV_FILES = ("pokemon_species.csv", "pokemon.csv", "pokemon_forms.csv")
REGISTRY_FILE = "pokemon_registry.json"  # in shared/, with the app's and backend's name data


@dataclass(frozen=True)
class Species:
    id: int
    name: str
    generation: int
    has_gender_differences: bool


@dataclass(frozen=True)
class Pokemon:
    id: int
    name: str
    species_id: int
    is_default: bool


@dataclass(frozen=True)
class Form:
    id: int
    name: str
    form_identifier: str
    pokemon_id: int
    is_default: bool
    is_battle_only: bool
    is_mega: bool


def norm(name: str) -> str:
    """Name with accents and separators removed, so Showdown's ``mrmime``
    meets PokéAPI's ``mr-mime``, koenig's ``garchomp-megaz`` meets
    ``garchomp-mega-z`` and ``Flabébé`` meets ``flabebe``."""
    plain = unicodedata.normalize("NFKD", name.lower())
    return "".join(c for c in plain if c.isascii() and c.isalnum())


@dataclass
class Names:
    species: dict[int, Species]
    pokemon: dict[int, Pokemon]
    forms: dict[int, Form]
    # Pokémon whose PokéAPI forms aren't real (all of them are the Pokémon).
    single_form: frozenset[str] = frozenset()
    # Derived lookups, filled by __post_init__.
    species_by_name: dict[str, Species] = field(init=False)
    pokemon_by_name: dict[str, Pokemon] = field(init=False)
    form_by_name: dict[str, Form] = field(init=False)
    default_pokemon: dict[int, Pokemon] = field(init=False)  # species id -> default Pokémon
    pokemon_of_species: dict[int, list[Pokemon]] = field(init=False)
    forms_of_pokemon: dict[int, list[Form]] = field(init=False)
    alias_of: dict[str, str] = field(init=False)  # default form's name -> its Pokémon's
    by_norm: dict[str, set[str]] = field(init=False)

    def __post_init__(self) -> None:
        self.species_by_name = {s.name: s for s in self.species.values()}
        self.pokemon_by_name = {p.name: p for p in self.pokemon.values()}
        self.form_by_name = {f.name: f for f in self.forms.values()}
        self.default_pokemon = {}
        self.pokemon_of_species = {}
        for p in sorted(self.pokemon.values(), key=lambda p: p.id):
            self.pokemon_of_species.setdefault(p.species_id, []).append(p)
            if p.is_default:
                self.default_pokemon.setdefault(p.species_id, p)
        self.forms_of_pokemon = {}
        for f in sorted(self.forms.values(), key=lambda f: f.id):
            self.forms_of_pokemon.setdefault(f.pokemon_id, []).append(f)
        self.alias_of = {}
        for p in self.pokemon.values():
            if p.name in self.single_form:
                forms = self.forms_of_pokemon.get(p.id, [])
            else:
                f = self.default_form(p.id)
                forms = [f] if f is not None else []
            for f in forms:
                if f.name != p.name:
                    self.alias_of[f.name] = p.name
        self.by_norm = {}
        for key in self.keys():
            self.by_norm.setdefault(norm(key), set()).add(key)

    # ── keys ────────────────────────────────────────────────────────────────

    def keys(self) -> set[str]:
        return set(self.pokemon_by_name) | set(self.form_by_name)

    def is_key(self, name: str) -> bool:
        return name in self.pokemon_by_name or name in self.form_by_name

    def default_form(self, pokemon_id: int) -> Form | None:
        """The form that is the Pokémon itself: the one with the Pokémon's
        id, else (varieties) the one PokéAPI flags as default."""
        forms = self.forms_of_pokemon.get(pokemon_id, [])
        return (next((f for f in forms if f.id == pokemon_id), None)
                or next((f for f in forms if f.is_default), None))

    def canonical(self, key: str) -> str:
        """``key``, or the Pokémon's key when ``key`` names its default form
        (``unown-a`` → ``unown``)."""
        return self.alias_of.get(key, key)

    def keys_for_pokemon(self, pokemon_id: int) -> tuple[str, ...]:
        """The key a Pokémon's files are filed under: its name (its default
        form, ``shellos-west``, is an alias of it)."""
        p = self.pokemon.get(pokemon_id)
        return (p.name,) if p else ()

    def keys_for(self, key: str) -> tuple[str, ...]:
        """``key``'s canonical key, or () when ``key`` isn't a name."""
        return (self.canonical(key),) if self.is_key(key) else ()

    def species_of(self, key: str) -> Species | None:
        p = self.pokemon_by_name.get(key)
        if p is None:
            f = self.form_by_name.get(key)
            p = self.pokemon.get(f.pokemon_id) if f else None
        return self.species.get(p.species_id) if p else None

    def species_default_keys(self, species_id: int) -> tuple[str, ...]:
        p = self.default_pokemon.get(species_id)
        return self.keys_for_pokemon(p.id) if p else ()

    def form_of_species(self, species_id: int, suffix: str) -> str | None:
        """The key for species ``species_id`` in form ``suffix``: a form whose
        identifier is ``suffix`` on any of the species' Pokémon, else a
        Pokémon or form named ``<species>-<suffix>``."""
        sp = self.species.get(species_id)
        if sp is None:
            return None
        for p in self.pokemon_of_species.get(species_id, []):
            for f in self.forms_of_pokemon.get(p.id, []):
                if f.form_identifier == suffix:
                    return f.name
        name = f"{sp.name}-{suffix}"
        return name if self.is_key(name) else None


def single_form_pokemon(shared_dir: Path) -> frozenset[str]:
    """``noCosmeticFormsPokemon`` from ``shared/pokemon_registry.json``: the
    Pokémon whose PokéAPI forms aren't real. Empty without the file."""
    try:
        registry = json.loads((shared_dir / REGISTRY_FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return frozenset()
    return frozenset(registry.get("noCosmeticFormsPokemon", []))


def load_names(csv_dir: Path, single_form: frozenset[str] | set[str] = frozenset()) -> Names:
    """Load the three CSVs from ``csv_dir`` (…/data/v2/csv)."""
    missing = [n for n in CSV_FILES if not (csv_dir / n).is_file()]
    if missing:
        raise FileNotFoundError(f"{csv_dir}: missing {', '.join(missing)}")

    def rows(name: str):
        with (csv_dir / name).open(encoding="utf-8", newline="") as f:
            yield from csv.DictReader(f)

    def flag(v: str) -> bool:
        return v.strip() == "1"

    species = {
        int(r["id"]): Species(int(r["id"]), r["identifier"], int(r["generation_id"]),
                              flag(r.get("has_gender_differences", "0")))
        for r in rows("pokemon_species.csv")
    }
    pokemon = {
        int(r["id"]): Pokemon(int(r["id"]), r["identifier"], int(r["species_id"]), flag(r["is_default"]))
        for r in rows("pokemon.csv")
    }
    forms = {
        int(r["id"]): Form(int(r["id"]), r["identifier"], r["form_identifier"], int(r["pokemon_id"]),
                           flag(r["is_default"]), flag(r["is_battle_only"]), flag(r["is_mega"]))
        for r in rows("pokemon_forms.csv")
    }
    return Names(species, pokemon, forms, frozenset(single_form))
