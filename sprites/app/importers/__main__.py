"""Sprite import command line (#354, #355).

    python -m app.importers import pokeapi showdown # named sources
    python -m app.importers import --all            # every enabled source
    python -m app.importers import pokeapi --force  # rebuild even if up to date
                                                    # (showdown: also accept a folder
                                                    # that lost >10% of its files)
    python -m app.importers status
    python -m app.importers prune [--dry-run]       # keep current + previous only
    python -m app.importers convert-webp            # WebP copies of animated PNGs
                                                    # already imported, then reindex

A successful import that changes a source prunes it automatically, and the
sprite index (#356) is rebuilt after any import that changed something
(--no-index skips that; python -m app.index build runs it on its own).

On the server: docker compose exec sprites python -m app.importers ...
"""

from __future__ import annotations

import argparse
import sys

from app.cli import echo, run_cli
from app.config import Settings
from app.importers import custom_import, git_import, showdown_import
from app.importers.common import SourceImportError, lock, lock_path
from app.importers.webp import derive_webp
from app.index.build import build_index
from app.importers.revisions import RevisionStore
from app.importers.run import resolve_names, run_imports
from app.importers.sources import CustomSource, GitSource, ShowdownSource, load_sources


def main(argv: list[str] | None = None, settings: Settings | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.importers", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p_import = sub.add_parser("import", help="import sources")
    p_import.add_argument("sources", nargs="*")
    p_import.add_argument("--all", action="store_true", help="every enabled source")
    p_import.add_argument("--force", action="store_true", help="rebuild even if up to date")
    p_import.add_argument("--no-prune", action="store_true",
                          help="keep older revisions and clone objects after importing")
    p_import.add_argument("--no-index", action="store_true",
                          help="don't rebuild the sprite index afterwards")

    sub.add_parser("status", help="show each source's current and previous revision")

    p_prune = sub.add_parser("prune", help="delete revisions other than current and previous")
    p_prune.add_argument("--dry-run", action="store_true")

    p_webp = sub.add_parser("convert-webp",
                            help="add WebP copies of the current revisions' animated PNGs, then rebuild the index")
    p_webp.add_argument("sources", nargs="*", help="git sources (default: every git source)")

    args = parser.parse_args(argv)
    settings = settings or Settings()
    try:
        sources = load_sources(settings.data_dir)
    except ValueError as exc:
        echo(f"error: {exc}", err=True)
        return 2

    log = echo

    if args.command == "import":
        if args.all == bool(args.sources):
            parser.error("name one or more sources, or pass --all")
        try:
            names = resolve_names(settings, None if args.all else args.sources)
        except ValueError as exc:
            parser.error(str(exc))
        result = run_imports(settings, names, force=args.force, prune=not args.no_prune,
                             index=not args.no_index, log=log,
                             warn=lambda msg: echo(msg, err=True))
        if result.failed:
            echo(f"failed: {', '.join(result.failed)} (their current revisions are unchanged)", err=True)
            return 1
        return 0

    if args.command == "status":
        for name, source in sources.items():
            state = RevisionStore(settings, name).load_state()
            flag = "" if source.enabled else " (disabled)"
            if isinstance(source, GitSource):
                print(f"{name}{flag}: {source.repo} @ {source.ref}")
            elif isinstance(source, CustomSource):
                print(f"{name}{flag}: {settings.data_dir / custom_import.FOLDER}")
            else:
                n = len(source.folders)
                print(f"{name}{flag}: {source.base_url} ({n} folder{'' if n == 1 else 's'})")
            for label, info in (("current", state.current), ("previous", state.previous)):
                if info:
                    print(f"  {label:8} {info.revision}  {info.file_count} files, "
                          f"{info.bytes / 1e6:.1f} MB, imported {info.imported_at}")
                elif label == "current":
                    print("  never imported")
        return 0

    if args.command == "prune":
        failed = []
        for name, source in sources.items():
            if args.dry_run:
                for p in RevisionStore(settings, name).prunable():
                    print(f"{name}: would remove {p.relative_to(settings.data_dir).as_posix()}")
                continue
            module = (showdown_import if isinstance(source, ShowdownSource)
                      else custom_import if isinstance(source, CustomSource) else git_import)
            try:
                module.prune_source(settings, name, log=log)
            except SourceImportError as exc:
                echo(f"error: {exc}", err=True)
                failed.append(name)
        return 1 if failed else 0

    if args.command == "convert-webp":
        names = args.sources or [n for n, s in sources.items() if isinstance(s, GitSource)]
        for name in names:
            if not isinstance(sources.get(name), GitSource):
                parser.error(f"{name}: not a git source")
            store = RevisionStore(settings, name)
            with lock(lock_path(settings, name)):
                state = store.load_state()
                if state.current is None:
                    echo(f"{name}: never imported, skipped")
                    continue
                previous = state.previous.revision if state.previous else None
                derive_webp(store, state.current.revision, previous, log=log,
                            warn=lambda msg: echo(msg, err=True))
        try:
            build_index(settings, log=log)
        except SourceImportError as exc:
            echo(f"error: {exc}", err=True)
            return 1
        return 0

    return 2  # unreachable: argparse requires a command


if __name__ == "__main__":
    sys.exit(run_cli("python -m app.importers", main))
