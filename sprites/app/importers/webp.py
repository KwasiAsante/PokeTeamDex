"""Animated PNG → lossless animated WebP copies.

Flutter web draws an APNG as a still image on every browser but Chromium:
its image-type sniffer treats every PNG as static, while GIF and WebP go
through the animated decoder. PokéAPI's Emerald and HeartGold/SoulSilver
``animated/`` sprites are APNGs, so they never moved on Firefox.

After a git source publishes a revision, every ``.png`` under an
``animated/`` folder that really is an APNG (has an ``acTL`` chunk) gets a
lossless animated ``.webp`` next to it, with the same frames, frame timings
and loop count. The original PNG is never touched.

What was converted is recorded per revision in
``<DATA_DIR>/imports/<source>/derived/<revision>.json`` as
``{png path: [webp path, sha256, size]}``. The index (``app.index.build``)
indexes the WebP in place of its PNG, so preference rules (which match on
source/game/style, never on a path) pick it up unchanged, and pins, manual
matches and ignored files on the PNG path are moved to the WebP path.

A WebP whose PNG is unchanged since the previous revision is hard-linked
from it instead of converted again. A PNG that fails to convert keeps
being served as it is, with a warning.
"""

from __future__ import annotations

import hashlib
import json
import os
import struct
from pathlib import Path, PurePosixPath
from typing import Callable

from app.importers.revisions import RevisionStore

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
DERIVED_DIR = "derived"


def is_candidate(path: str) -> bool:
    """A ``.png`` inside an ``animated`` folder (checked for acTL later)."""
    p = PurePosixPath(path)
    return p.suffix.lower() == ".png" and "animated" in p.parts[:-1]


def webp_path(path: str) -> str:
    return str(PurePosixPath(path).with_suffix(".webp"))


def is_apng(path: Path) -> bool:
    """True when the PNG has an ``acTL`` chunk before its image data."""
    with path.open("rb") as f:
        if f.read(8) != PNG_SIGNATURE:
            return False
        while True:
            header = f.read(8)
            if len(header) < 8:
                return False
            length, ctype = struct.unpack(">I4s", header)
            if ctype == b"acTL":
                return True
            if ctype in (b"IDAT", b"IEND"):
                return False
            f.seek(length + 4, os.SEEK_CUR)  # data + CRC


def convert(src: Path, dest: Path) -> int:
    """Write ``src`` (an APNG) to ``dest`` as a lossless animated WebP and
    return its frame count. libwebp merges consecutive identical frames
    (adding their durations), so the count can be lower than the APNG's;
    what must match is the timeline (:func:`timeline`), and a ValueError
    is raised if it doesn't."""
    from PIL import Image  # imported here so the API process never loads it

    with Image.open(src) as im:
        frames, durations = [], []
        for i in range(getattr(im, "n_frames", 1)):
            im.seek(i)
            frames.append(im.convert("RGBA"))
            # APNG delays are fractions (e.g. 1/60 s); WebP stores whole ms.
            durations.append(max(1, round(im.info.get("duration") or 100)))
        loop = int(im.info.get("loop", 0))
    tmp = dest.with_name(dest.name + ".tmp")
    frames[0].save(tmp, "WEBP", save_all=True, append_images=frames[1:], duration=durations,
                   loop=loop, lossless=True, quality=100, method=4, exact=True)
    try:
        with Image.open(src) as a, Image.open(tmp) as b:
            want, got = timeline(a), timeline(b)
            count = getattr(b, "n_frames", 1)
        if [px for _d, px, _n in want] != [px for _d, px, _n in got]:
            raise ValueError(f"frames differ ({len(want)} distinct in, {len(got)} out)")
        # Each APNG delay was rounded to whole ms: allow 0.5 ms per frame.
        if any(abs(w[0] - g[0]) > 0.5 * w[2] + 0.01 for w, g in zip(want, got)):
            raise ValueError("frame timings differ")
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    os.replace(tmp, dest)
    return count


def timeline(im) -> list[list]:
    """The animation as shown: [duration, RGBA bytes, frames] per run of identical
    frames, with fully transparent pixels' hidden colour zeroed."""
    out: list[list] = []
    for i in range(getattr(im, "n_frames", 1)):
        im.seek(i)
        rgba = im.convert("RGBA")
        alpha = rgba.getchannel("A")
        clear = alpha.point(lambda a: 255 if a == 0 else 0)
        if clear.getbbox():
            rgba = rgba.copy()
            rgba.paste((0, 0, 0, 0), mask=clear)
        px = rgba.tobytes()
        d = float(im.info.get("duration") or 100)
        if out and out[-1][1] == px:
            out[-1][0] += d
            out[-1][2] += 1
        else:
            out.append([d, px, 1])
    return out


def derived_path(store: RevisionStore, revision: str) -> Path:
    return store.manifest_dir / DERIVED_DIR / f"{revision}.json"


def load_derived(store: RevisionStore, revision: str) -> dict[str, list]:
    path = derived_path(store, revision)
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def derive_webp(store: RevisionStore, revision: str, base_revision: str | None, *,
                log: Callable[[str], None] = print,
                warn: Callable[[str], None] | None = None) -> dict[str, list]:
    """Write a WebP next to every APNG in ``revision`` and record them.
    ``base_revision``: the revision published before it, whose WebPs are
    reused for unchanged PNGs."""
    warn = warn or log
    root = store.source_dir / revision
    manifest = store.load_manifest(revision)
    base_manifest = store.load_manifest(base_revision) if base_revision else {}
    base_derived = load_derived(store, base_revision) if base_revision else {}
    base_root = store.source_dir / base_revision if base_revision else None

    derived: dict[str, list] = {}
    converted = reused = failed = 0
    for rel, (digest, _size) in sorted(manifest.items()):
        if not is_candidate(rel):
            continue
        src = root / rel
        out_rel = webp_path(rel)
        dest = root / out_rel
        old = base_derived.get(rel)
        if (old and base_root is not None and base_manifest.get(rel, [None])[0] == digest
                and old[0] == out_rel):
            try:
                dest.unlink(missing_ok=True)
                os.link(base_root / out_rel, dest)
                derived[rel] = old
                reused += 1
                continue
            except OSError:
                pass  # gone or another filesystem: convert again
        try:
            if not is_apng(src):
                continue
            convert(src, dest)
        except Exception as exc:  # a bad file must never fail the import
            warn(f"warning: {store.source}: {rel}: not converted to WebP ({exc}); serving the PNG")
            failed += 1
            continue
        derived[rel] = [out_rel, *_hash(dest)]
        converted += 1

    path = derived_path(store, revision)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(derived, indent=1, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)
    if derived or failed:
        log(f"{store.source}: animated PNG → WebP: {converted} converted, {reused} reused"
            + (f", {failed} failed" if failed else ""))
    return derived


def prunable(store: RevisionStore, kept: set[str]) -> list[Path]:
    folder = store.manifest_dir / DERIVED_DIR
    if not folder.is_dir():
        return []
    return [p for p in sorted(folder.glob("*.json")) if p.stem not in kept]


def _hash(path: Path) -> tuple[str, int]:
    data = path.read_bytes()
    return hashlib.sha256(data).hexdigest(), len(data)
