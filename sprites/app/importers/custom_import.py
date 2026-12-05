"""The ``custom`` source (#392): hand-picked art for what no other source
has (a fan-made Unown A in the official-artwork style, …).

Files live in ``<DATA_DIR>/custom/``, the source of truth, written by the
admin UI's uploads or dropped there by hand. Each is filed under the
Pokémon or form it's for, and named for its kind and variant::

    custom/
      unown/artwork.png                  official artwork
      unown/artwork-shiny.png
      pikachu/battle_front-gen5.gif      a gen's battle sprite (gen only here)
      meowstic/icon-female-shiny.webp
      unown/artwork--fanart.png          "--<label>": a style, to tell two apart
      items/leftovers/sprite.png         an item's sprite (#416, uploads #418)
      misc/ribbon/champion-ribbon/sprite--fan.png   a misc entry's
      credits.yaml                       who made each file

``credits.yaml`` maps a file to its credit: ``artist`` (required for an
upload), ``link`` and ``note`` (e.g. the licence or permission)::

    unown/artwork.png: {artist: Someone, link: "https://…", note: used with permission}

Importing publishes the folder's images as a revision like any other
source (files/custom/<revision>/…), so they are indexed, pinnable and
usable in rules. No default rule names ``custom``: a custom file is only
used where a pin or rule asks for it. Credits stay in the folder (editing
one doesn't publish a new revision).
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import yaml

from app.config import Settings
from app.importers.common import ImportResult, SourceImportError, lock, lock_path, prune_revisions
from app.importers.revisions import RevisionStore

FOLDER = "custom"
CREDITS_FILE = "credits.yaml"
EXTENSIONS = (".png", ".gif", ".webp")
KINDS = ("artwork", "home", "battle_front", "icon")
CREDIT_FIELDS = ("artist", "link", "note")

_NAME = re.compile(r"^(?P<kind>[a-z_]+)(?P<flags>(?:-(?:shiny|female|gen[1-9]))*)(?:--(?P<style>[a-z0-9-]+))?"
                   r"(?P<ext>\.(?:png|gif|webp))$")
_KEY = re.compile(r"^[a-z0-9][a-z0-9-]*$")


class CreditError(ValueError):
    """An upload or credit edit without the credit it needs."""


@dataclass(frozen=True)
class Parsed:
    kind: str
    gen: int | None
    style: str
    shiny: bool
    female: bool


def parse_name(name: str) -> Parsed | None:
    """What a file name says: kind, gen (battle sprites only), shiny,
    female and an optional style label. None for a name it can't read."""
    m = _NAME.match(name)
    if m is None or m["kind"] not in KINDS:
        return None
    flags = [f for f in m["flags"].split("-") if f]
    if len(flags) != len(set(f[:3] for f in flags)):  # each flag at most once (gen counted once)
        return None
    gens = [int(f[3:]) for f in flags if f.startswith("gen")]
    if gens and m["kind"] != "battle_front":
        return None
    return Parsed(kind=m["kind"], gen=gens[0] if gens else None, style=m["style"] or "",
                  shiny="shiny" in flags, female="female" in flags)


def file_name(kind: str, *, shiny: bool = False, female: bool = False, gen: int | None = None,
              style: str = "", suffix: str = ".png") -> str:
    """The name ``parse_name`` reads back as these values."""
    flags = (f"-gen{gen}" if gen else "") + ("-shiny" if shiny else "") + ("-female" if female else "")
    return f"{kind}{flags}{'--' + style if style else ''}{suffix}"


def folder(settings: Settings) -> Path:
    return settings.data_dir / FOLDER


# Item and misc art (#416): items/<key>/sprite….png, misc/<category>/<name>/sprite….png.
OTHER_FOLDERS = {"items": "items/*/*", "misc": "misc/*/*/*"}


def images(settings: Settings) -> list[str]:
    """Every image in the folder, as <key>/<name> paths, plus item and
    misc art as items/<key>/<name> and misc/<category>/<name>/<file>."""
    root = folder(settings)
    if not root.is_dir():
        return []
    found = [p for pattern in ("*/*", *OTHER_FOLDERS.values()) for p in root.glob(pattern)]
    return sorted(p.relative_to(root).as_posix() for p in found
                  if p.is_file() and p.suffix.lower() in EXTENSIONS and not p.name.startswith("."))


def domain_of(path: str) -> str:
    """'item' or 'misc' for item/misc art, else 'pokemon'."""
    top = path.split("/", 1)[0]
    return {"items": "item", "misc": "misc"}.get(top, "pokemon") if path.count("/") >= 2 else "pokemon"


# ── credits ──────────────────────────────────────────────────────────────────


def credits_for(settings: Settings) -> dict[str, dict[str, str]]:
    path = folder(settings) / CREDITS_FILE
    if not path.is_file():
        return {}
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        return {}
    return {str(k): {f: str(v[f]) for f in CREDIT_FIELDS if isinstance(v, dict) and v.get(f)}
            for k, v in raw.items()}


def _clean_credit(credit: dict) -> dict[str, str]:
    out = {f: str(credit.get(f) or "").strip() for f in CREDIT_FIELDS}
    if not out["artist"]:
        raise CreditError("a custom file needs its artist (who made it)")
    return {f: v for f, v in out.items() if v}


def _write_credits(settings: Settings, credits: dict[str, dict[str, str]]) -> None:
    root = folder(settings)
    root.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(dict(sorted(credits.items())), sort_keys=False, allow_unicode=True)
    tmp = root / f".{CREDITS_FILE}.tmp"
    tmp.write_text("# Who made each custom file (#392): artist, link, note.\n" + text, encoding="utf-8")
    tmp.replace(root / CREDITS_FILE)


def set_credit(settings: Settings, path: str, credit: dict) -> None:
    credits = credits_for(settings)
    credits[path] = _clean_credit(credit)
    _write_credits(settings, credits)


# ── uploads (the admin API) ──────────────────────────────────────────────────


def write_upload(settings: Settings, *, key: str, kind: str, shiny: bool, female: bool, gen: int | None,
                 content: bytes, suffix: str, credit: dict, style: str = "") -> str:
    """Save an uploaded file under its Pokémon and name, replacing a file
    for the same kind and variant (whatever its extension), and record its
    credit. Returns its <key>/<name> path. The caller imports the source."""
    credit = _clean_credit(credit)
    suffix = suffix.lower()
    if not _KEY.match(key):
        raise ValueError(f"{key!r} is not a Pokémon or form name")
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    if gen is not None and (kind != "battle_front" or not 1 <= gen <= 9):
        raise ValueError("a gen is only for battle sprites (1-9)")
    if suffix not in EXTENSIONS:
        raise ValueError(f"upload a {', '.join(e[1:] for e in EXTENSIONS)} file")
    if style and not re.fullmatch(r"[a-z0-9-]+", style):
        raise ValueError("a label is lower-case letters, digits and hyphens")
    target_dir = folder(settings) / key
    target_dir.mkdir(parents=True, exist_ok=True)
    name = file_name(kind, shiny=shiny, female=female, gen=gen, style=style, suffix=suffix)
    for ext in EXTENSIONS:  # one file per kind and variant
        other = target_dir / file_name(kind, shiny=shiny, female=female, gen=gen, style=style, suffix=ext)
        if other.name != name and other.exists():
            other.unlink()
    tmp = target_dir / f".{name}.tmp"
    tmp.write_bytes(content)
    tmp.replace(target_dir / name)
    path = f"{key}/{name}"
    credits = credits_for(settings)
    credits[path] = credit
    _write_credits(settings, credits)
    return path


def write_domain_upload(settings: Settings, *, domain: str, key: str, content: bytes, suffix: str,
                        credit: dict, style: str = "") -> str:
    """Save an uploaded item or misc file (#418) as
    ``items/<key>/sprite[--style].<ext>`` or
    ``misc/<category>/<name>/sprite[--style].<ext>``, replacing the same
    style whatever its extension, and record its credit. ``key`` is the item
    name or ``<category>/<name>``. The caller imports the source."""
    credit = _clean_credit(credit)
    suffix = suffix.lower()
    parts = key.split("/")
    if domain == "item":
        if len(parts) != 1 or not _KEY.match(key):
            raise ValueError(f"{key!r} is not an item name")
        target_dir = folder(settings) / "items" / key
    elif domain == "misc":
        if len(parts) != 2 or not all(_KEY.match(p) for p in parts):
            raise ValueError(f"{key!r} is not a misc key (<category>/<name>)")
        target_dir = folder(settings) / "misc" / parts[0] / parts[1]
    else:
        raise ValueError(f"domain must be item or misc, not {domain!r}")
    if suffix not in EXTENSIONS:
        raise ValueError(f"upload a {', '.join(e[1:] for e in EXTENSIONS)} file")
    if style and not re.fullmatch(r"[a-z0-9-]+", style):
        raise ValueError("a label is lower-case letters, digits and hyphens")
    target_dir.mkdir(parents=True, exist_ok=True)
    stem = f"sprite{'--' + style if style else ''}"
    for ext in EXTENSIONS:  # one file per style
        other = target_dir / f"{stem}{ext}"
        if ext != suffix and other.exists():
            other.unlink()
    tmp = target_dir / f".{stem}{suffix}.tmp"
    tmp.write_bytes(content)
    tmp.replace(target_dir / f"{stem}{suffix}")
    path = target_dir.joinpath(f"{stem}{suffix}").relative_to(folder(settings)).as_posix()
    credits = credits_for(settings)
    credits[path] = credit
    _write_credits(settings, credits)
    return path


def delete_file(settings: Settings, path: str) -> bool:
    """Remove a custom file and its credit. The caller imports the source."""
    target = folder(settings) / path
    if ".." in Path(path).parts or not target.is_file():
        return False
    target.unlink()
    try:
        target.parent.rmdir()  # its Pokémon's folder, if now empty
    except OSError:
        pass
    credits = credits_for(settings)
    if credits.pop(path, None) is not None:
        _write_credits(settings, credits)
    return True


# ── import ───────────────────────────────────────────────────────────────────


def import_custom(settings: Settings, source, *, force: bool = False, prune: bool = True,
                  log: Callable[[str], None] = print) -> ImportResult:
    """Publish the folder's images as a new revision if they changed."""
    name = source.name
    store = RevisionStore(settings, name)
    with lock(lock_path(settings, name)):
        root = folder(settings)
        paths = images(settings)
        digest = hashlib.sha256()
        for p in paths:
            digest.update(p.encode() + b"\0" + hashlib.sha256((root / p).read_bytes()).digest())
        upstream = "folder-" + digest.hexdigest()[:16]
        current = store.load_state().current
        if current is None and not paths:
            log(f"{name}: no files in {root} yet")
            return ImportResult(name, "up-to-date", None)
        if not force and current is not None and current.upstream == upstream and store.is_current(current.revision):
            log(f"{name}: up to date at {current.revision}")
            return ImportResult(name, "up-to-date", current)
        revision = _new_revision(store)
        log(f"{name}: publishing {len(paths)} files as {revision}")
        try:
            info, diff = store.publish(revision, upstream, root, paths)
        except OSError as exc:
            raise SourceImportError(f"{name}: can't publish {root}: {exc}") from exc
        log(diff.summary(sample=0 if current is None else 10))
        if prune:
            prune_revisions(settings, store, log)
        return ImportResult(name, "imported", info, diff)


def prune_source(settings: Settings, name: str, *, log: Callable[[str], None] = print) -> list[Path]:
    with lock(lock_path(settings, name)):
        return prune_revisions(settings, RevisionStore(settings, name), log)


def _new_revision(store: RevisionStore) -> str:
    """The time, to the second (uploads come more often than imports)."""
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H%M%S")
    taken = store.load_state().kept()
    candidate, n = stamp, 1
    while candidate in taken or (store.source_dir / candidate).exists():
        n += 1
        candidate = f"{stamp}.{n}"
    return candidate
