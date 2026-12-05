"""Response and request models for /docs (#405).

Response models describe what the routes already return; they must never
change it:

- ``extra="allow"``: a field the model doesn't declare is kept, not dropped.
- Routes use ``response_model_exclude_unset=True``, so a field a route leaves
  out (a pin's ``note``, an ignored file's ``note``) stays out instead of
  appearing as null.
- Fields are declared in the order the routes emit them, so JSON key order
  is unchanged.

Request models are only published as schemas (see ``body_schema``): the
routes still take ``dict``/``list`` bodies and check them themselves, so
their error messages and status codes are unchanged.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, WithJsonSchema


class _Open(BaseModel):
    model_config = ConfigDict(extra="allow")


_FLUSH = ("How flushing the backend's image cache went: 'ok (N cached rows evicted)', "
          "'skipped: …' or 'failed: …'. A failed flush doesn't undo the change.")


# ── shared ───────────────────────────────────────────────────────────────────


class HealthResponse(_Open):
    """The service is up."""

    status: str = Field(description="Always 'ok'.")
    files_dir: bool = Field(description="False when the files directory is missing.")


class Ok(_Open):
    """The change was made."""

    ok: bool = Field(description="Always true; failures are HTTP errors.")


class OkFlushed(Ok):
    """The change was saved and the backend's image cache flushed."""

    cache_flush: str = Field(description=_FLUSH)


# ── lookup ───────────────────────────────────────────────────────────────────


class AssetFile(_Open):
    """One indexed image file."""

    url: str = Field(description="Public URL of the file.")
    source: str = Field(description="Source it came from: pokeapi, koenig, showdown or custom.")
    path: str = Field(description="Path within the source.")
    kind: str = Field(description="icon, battle_front, home, artwork or dream_world.")
    gen: int | None = Field(description="Generation, for battle sprites.")
    game: str | None = Field(description="Game folder, e.g. 'black-white'.")
    style: str | None = Field(description="Style within the game, e.g. 'animated', 'transparent'.")
    shiny: bool
    female: bool
    bonus: bool = Field(description="Extra art no rule chooses (shown in the admin UI only).")
    width: int | None
    height: int | None
    match: str = Field(description="How the file got this key: 'auto' (the matcher) or 'manual' (by hand).")
    sha256: str | None


class AssetsResponse(_Open):
    """Every indexed file for a Pokémon or form."""

    key: str
    count: int = Field(description="Number of files.")
    sources: dict[str, dict[str, list[AssetFile]]] = Field(description="Source → kind → files.")


# ── preferences ──────────────────────────────────────────────────────────────


class Candidate(_Open):
    """One entry of a rule's candidate list: the files it allows, or another
    field's answer. Needs exactly one of ``source``, ``use`` or ``same_as``.
    A filter left out matches anything; ``""`` matches an empty value."""

    use: str | None = Field(default=None, description="Use another SpriteUrlsFull field's answer.")
    same_as: str | None = Field(default=None, description="'non-totem': answer like the non-Totem counterpart.")
    source: str | None = Field(default=None, description="Files from this source.")
    kind: str | None = Field(default=None, description="Only this kind of file.")
    gen: int | None = Field(default=None, description="Only this generation's files (1–9).")
    game: str | None = Field(default=None, description="Only this game folder.")
    style: str | None = Field(default=None, description="Only this style.")
    for_: str | None = Field(default=None, alias="for",
                             description="'pokemon' (varieties) or 'forms' (form entries) only.")
    of: str | None = Field(default=None, description="'species': look at the species' default Pokémon's files.")
    distinct: bool | None = Field(
        default=None, description="Skip files that are byte-for-byte copies of the default Pokémon's.")
    authoritative: bool | None = Field(
        default=None, description="Stop here when the source has the Pokémon at all, even without this variant.")

    model_config = ConfigDict(extra="allow", populate_by_name=True)


# A rule table: target → scope → candidates. Gen scopes are integer keys in
# the stored document (``1:``), the others strings (``any``, ``none``).
RuleTable = dict[str, dict[str | int, list[Candidate]]]


class PinEntry(_Open):
    """A pinned file for one field."""

    field: str = Field(description="The SpriteUrlsFull field.")
    gen: int | None = Field(default=None, description="The gen it's for; left out: every gen.")
    source: str
    path: str
    note: str | None = Field(default=None, description="Why it's pinned; left out when empty.")


class PokemonPreferences(_Open):
    """One Pokémon's own rules and pins."""

    rules: RuleTable | None = Field(default=None, description="Target → scope → candidates.")
    pins: list[PinEntry] | None = None


class DomainPin(_Open):
    """An item's or misc entry's pinned file (its one field, sprite)."""

    source: str
    path: str
    note: str | None = Field(default=None, description="Why it's pinned; left out when empty.")


class DomainKeyPreferences(_Open):
    """One item's or misc entry's own rule and pin."""

    rules: RuleTable | None = Field(default=None, description="'sprite' → 'any' → candidates.")
    pins: list[DomainPin] | None = Field(default=None, description="At most one.")


class DomainPreferences(_Open):
    """The items or misc section (#417, #423)."""

    rules: RuleTable = Field(description="Global rules: target ('sprite' for items, the category for misc) "
                                         "→ 'any' → candidates (source, kind, gen, game, style only).")
    keys: dict[str, DomainKeyPreferences] | None = Field(
        default=None, description="Per-key rules and pins; left out when there are none.")


class PreferencesDocument(_Open):
    """Every rule and pin: the structure of preferences.yaml."""

    version: int = Field(description="Document format version (1).")
    rules: RuleTable = Field(description="Global rules: target → scope → candidates.")
    pokemon: dict[str, PokemonPreferences] | None = Field(
        default=None, description="Per-Pokémon rules and pins, by key; left out when there are none.")
    items: DomainPreferences | None = Field(
        default=None, description="Item sprite rules and pins (#417); left out when there are none. A document "
                                  "sent without it leaves the stored item preferences as they are.")
    misc: DomainPreferences | None = Field(
        default=None, description="Misc sprite rules and pins (#423); same as items.")


class ImportPreferencesResult(OkFlushed):
    """The document was saved."""

    warnings: list[str] = Field(
        description="What was saved but does nothing yet: unknown names, pins to files not in the index.")
    misc_cache_flush: str | None = Field(
        default=None, description="Only when the document has a misc section: how dropping the backend's misc "
                                  "copy went (#418).")


class PreviewItem(_Open):
    """One Pokémon/form, item or misc entry whose file would change."""

    key: str
    label: str = Field(description="Name shown in the admin UI (an alias's name where it has one).")
    gens: str = Field(description="Where it changes: 'everywhere' (always, for items and misc), or e.g. "
                                  "'Pokédex, gen 5'.")
    before: str | None = Field(description="URL of the file now; null for none.")
    after: str | None = Field(description="URL of the file after the change; null for none.")
    before_why: str | None = Field(description="The rule that chooses it now.")
    after_why: str | None = Field(description="The rule that would choose it.")


class PreviewField(_Open):
    domain: str = Field(description="pokemon, item or misc (#418).")
    field: str = Field(description="The SpriteUrlsFull field; 'sprite' for items and misc.")
    items: list[PreviewItem]


class PreviewResult(_Open):
    """What a change would do to the app's images. Nothing is saved."""

    total: int = Field(description="Changed images, across fields.")
    keys: int = Field(description="Pokémon/forms, items and misc entries with at least one changed image.")
    fields: list[PreviewField]
    seconds: float = Field(description="How long the preview took.")


# ── files ────────────────────────────────────────────────────────────────────


class UnmatchedFile(_Open):
    """A file no Pokémon, item or misc name was found for."""

    source: str
    path: str
    domain: str = Field(description="pokemon, item or misc: what its keys name (#418).")
    reason: str = Field(description="Why the matcher gave up.")
    guess: str | None = Field(description="Its best guess of the Pokémon, if any.")
    note: str | None = Field(default=None, description="Only for ignored files: why.")
    keys: list[str] | None = Field(default=None, description="Only for assigned files: the keys given by hand.")


class UnmatchedResponse(_Open):
    count: int
    files: list[UnmatchedFile]


class FileKeysResult(_Open):
    """The file's hand-made keys were replaced."""

    ok: bool
    keys: list[str] = Field(description="The keys it has now (lowercased, aliases resolved).")
    cache_flush: str = Field(description=_FLUSH)


# ── imports ──────────────────────────────────────────────────────────────────


class ImportRunResult(_Open):
    imported: list[str] = Field(description="Sources that got a new revision.")
    up_to_date: list[str] = Field(description="Sources that hadn't changed.")
    failed: dict[str, str] = Field(description="Source → error.")
    index: str = Field(description="'rebuilt', 'not needed', 'skipped', or a warning.")


class ImportJob(_Open):
    """The running or last background import."""

    sources: list[str]
    force: bool
    status: str = Field(description="running, done or failed.")
    started_at: str = Field(description="ISO 8601 time.")
    finished_at: str | None
    result: ImportRunResult | None = Field(description="null while running.")
    error: str | None
    cache_flush: str | None = Field(description=_FLUSH)
    misc_cache_flush: str | None = Field(default=None, description="How dropping the backend's misc copy went.")
    log: list[str] = Field(description="Progress lines.")


# ── custom art ───────────────────────────────────────────────────────────────


class CustomPin(_Open):
    """A pin that uses a custom file."""

    key: str
    field: str
    gen: int = Field(description="0: every gen.")


class CustomFile(_Open):
    """A file in the custom folder."""

    path: str = Field(description="<key>/<name>, e.g. 'unown/artwork.png'; items/<key>/<name> and "
                                  "misc/<category>/<name>/<file> for item and misc art.")
    domain: str = Field(description="pokemon, item or misc (#418).")
    key: str = Field(description="The Pokémon, item or misc entry it's filed under.")
    name: str = Field(description="File name: <kind>[-shiny][-female][-genN][--style].<ext>; "
                                  "sprite[--style].<ext> for item and misc art.")
    kind: str | None = Field(description="What its name says; null when the name doesn't parse.")
    shiny: bool
    female: bool
    gen: int | None
    style: str
    field: str | None = Field(description="The SpriteUrlsFull field it fills; 'sprite' for item and misc art.")
    indexed: bool = Field(description="True when the index has it under a key.")
    keys: list[str]
    problem: str | None = Field(description="Why it isn't indexed, if it isn't.")
    url: str | None = Field(description="Public URL; null until it's imported.")
    credit: dict[str, str] = Field(description="artist, link, note.")
    used_by: list[CustomPin] = Field(description="Pins that use it.")


class CustomFilesResponse(_Open):
    files: list[CustomFile]
    folder: str = Field(description="The custom folder on the server.")


class UploadResult(_Open):
    ok: bool
    path: str = Field(description="Where it was saved, e.g. 'unown/artwork.png'.")
    pinned: str | None = Field(description="The field it was pinned to, if any.")
    index: str = Field(description="How the index rebuild went.")
    cache_flush: str = Field(description=_FLUSH)


class DeleteCustomResult(_Open):
    ok: bool
    unpinned: list[CustomPin] = Field(description="The pins that used it, now removed.")
    index: str = Field(description="How the index rebuild went.")
    cache_flush: str = Field(description=_FLUSH)


# ── request bodies (schema only) ─────────────────────────────────────────────


class PinBody(BaseModel):
    """The file to pin."""

    source: str = Field(description="The file's source, as /v1/pokemon/{key}/assets lists it.")
    path: str = Field(description="The file's path within its source.")
    note: str | None = Field(default=None, description="Why it's pinned.")


class FileKeysBody(BaseModel):
    keys: list[str] = Field(description="What the file is, by its kind: PokéAPI Pokémon or form names, item "
                                        "names or misc keys (<category>/<name>); [] removes the hand-made keys.")


class NoteBody(BaseModel):
    note: str | None = Field(default=None, description="Why it's ignored.")


class CreditBody(BaseModel):
    artist: str = Field(description="Who made it (required).")
    link: str | None = Field(default=None, description="Where it's from.")
    note: str | None = Field(default=None, description="e.g. the licence or permission.")


class PreviewRule(BaseModel):
    domain: str | None = Field(default="pokemon", description="pokemon, item or misc (#418).")
    key: str | None = Field(default=None, description="A Pokémon's, item's or misc entry's own rule; null for a "
                                                      "global rule.")
    target: str
    scope: str
    cands: list[Candidate] | None = Field(description="The new candidate list; null to delete the rule.")


class PreviewBody(BaseModel):
    """Exactly one of ``rule``, ``yaml`` or ``reset``."""

    rule: PreviewRule | None = Field(default=None, description="One rule change.")
    yaml: str | None = Field(default=None, description="A whole preferences document.")
    reset: bool | None = Field(default=None, description="true: the image's preferences.yaml.")


def body_schema(model: type[BaseModel] | None = None, *, array_of: type[BaseModel] | None = None) -> WithJsonSchema:
    """Publish ``model`` (or a list of ``array_of``) as a body's schema
    without validating with it. Refers to the model's entry in
    components/schemas, which ``register_schemas`` adds."""
    if array_of is not None:
        return WithJsonSchema({"type": "array", "items": {"$ref": f"#/components/schemas/{array_of.__name__}"}})
    return WithJsonSchema({"$ref": f"#/components/schemas/{model.__name__}"})


BODY_MODELS: tuple[type[BaseModel], ...] = (PinBody, FileKeysBody, NoteBody, CreditBody, PreviewBody, Candidate)
