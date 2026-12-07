#!/usr/bin/env python3
"""Export a service's OpenAPI schema for the docs site's API reference (#403).

Imports the service's ``app.main`` in a separate interpreter (both services are
packages named ``app``, with different dependencies) and calls ``app.openapi()``.
No server or database is needed: the backend gets dummy required settings, the
sprite service a temporary data dir. The schema is checked before it is written,
so a broken import or the wrong service never ships an empty reference.

Usage:
    python scripts/export_openapi.py --service backend --out docs/site/reference/backend.json \
        [--python backend/.venv/bin/python]
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

SERVICES: dict[str, dict] = {
    "backend": {"dir": "backend", "title": "PokeTeamDex API"},
    "sprites": {"dir": "sprites", "title": "PokeTeamDex Sprite Service"},
}

_SNIPPET = "import json; from app.main import app; print(json.dumps(app.openapi()))"


def service_env(service: str, tmp: Path) -> dict[str, str]:
    """The environment that lets ``service`` import without real settings."""
    if service not in SERVICES:
        raise ValueError(f"unknown service {service!r}; expected one of {sorted(SERVICES)}")
    env = dict(os.environ)
    if service == "backend":
        env["DATABASE_URL"] = "postgresql+asyncpg://docs:docs@localhost/docs"
        env["SECRET_KEY"] = "docs-build-not-a-secret"
        env["DEBUG"] = "false"
    else:
        env["DATA_DIR"] = str(tmp / "data")
    return env


def check_schema(schema: dict, service: str) -> None:
    """Raise ValueError unless ``schema`` looks like ``service``'s real schema."""
    expected = SERVICES[service]["title"]
    title = (schema.get("info") or {}).get("title")
    if title != expected:
        raise ValueError(f"{service}: schema title is {title!r}, expected {expected!r}")
    if not schema.get("paths"):
        raise ValueError(f"{service}: schema has no paths")
    for server in schema.get("servers") or []:
        if "duckdns.org" in str(server.get("url", "")):
            raise ValueError(f"{service}: schema points at the hosted instance ({server['url']})")


def export_schema(service: str, out: Path, python: str = sys.executable) -> dict:
    """Export, check and write ``service``'s schema to ``out``; return it."""
    # The child runs in the service's folder, so a relative interpreter path
    # (backend/.venv/bin/python) must be made absolute from the caller's cwd first.
    if os.sep in python:
        python = os.path.abspath(python)  # not resolve(): keep the venv symlink
    with tempfile.TemporaryDirectory() as tmp:
        result = subprocess.run(
            [python, "-c", _SNIPPET],
            cwd=REPO / SERVICES[service]["dir"],
            env=service_env(service, Path(tmp)),
            capture_output=True,
            text=True,
            check=True,
        )
    try:
        schema = json.loads(result.stdout)
    except json.JSONDecodeError as e:
        raise ValueError(f"{service}: output is not JSON: {e}") from e
    check_schema(schema, service)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(schema, indent=2, ensure_ascii=False) + "\n")
    return schema


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--service", required=True, choices=sorted(SERVICES))
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--python", default=sys.executable,
                        help="interpreter with the service's requirements installed")
    args = parser.parse_args(argv)
    try:
        schema = export_schema(args.service, args.out, python=args.python)
    except FileNotFoundError as e:
        print(f"error: interpreter not found: {e.filename}", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as e:
        print(f"error: {args.service} import failed:\n{e.stderr}", file=sys.stderr)
        return 1
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"{args.service}: {len(schema['paths'])} paths → {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
