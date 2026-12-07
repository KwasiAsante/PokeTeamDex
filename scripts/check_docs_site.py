#!/usr/bin/env python3
"""Check the docs site (#403) for the mistakes a build won't catch.

- Absolute links (`](/x)`, `href="/x"`): they work locally but 404 on GitHub
  Pages, where the site lives under /PokeTeamDex/.
- Secrets copied from env files or server notes: webhook URLs, GitHub tokens,
  database URLs with a real password, IP addresses.
- The built API reference: both schemas present and free of secrets (route
  docstrings publish through them), and each page loading its schema from the
  parent folder (pages are served at reference/<svc>/).

Usage:
    python scripts/check_docs_site.py --docs docs/site --site site
"""

import argparse
import re
import sys
from pathlib import Path

_MD_LINK = re.compile(r"\]\((/[^/)][^)]*|/)\)")
_HTML_LINK = re.compile(r"""\b(?:href|src)=["'](/[^/"'][^"']*|/)["']""")

_WEBHOOK = re.compile(r"discord(?:app)?\.com/api/webhooks/\d+\S*")
_GH_TOKEN = re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}")
_DB_URL = re.compile(r"postgres(?:ql)?(?:\+asyncpg)?://[^\s:@<>/]+:([^\s@<>]+)@")
_IP = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
# Database URL passwords that are placeholders or local-dev defaults, not secrets.
_PLACEHOLDER_PASSWORDS = {"password", "postgres", "docs", "test", "pass", "secret", "dev"}
_LOCAL_IPS = {"127.0.0.1", "0.0.0.0", "10.0.2.2"}  # 10.0.2.2: Android emulator → host


def find_absolute_links(md: str) -> list[str]:
    """Site-absolute link targets in markdown or inline HTML."""
    return _MD_LINK.findall(md) + _HTML_LINK.findall(md)


def find_secrets(text: str) -> list[str]:
    """Things that look like real secrets or server addresses."""
    found = _WEBHOOK.findall(text) + _GH_TOKEN.findall(text)
    for m in _DB_URL.finditer(text):
        password = m.group(1)
        if "…" in password or password.lower() in _PLACEHOLDER_PASSWORDS:
            continue
        found.append(m.group(0))
    found += [ip for ip in _IP.findall(text) if ip not in _LOCAL_IPS]
    return found


def check_built_site(site: Path) -> list[str]:
    """Problems with the built API reference under ``site``."""
    problems = []
    for svc in ("backend", "sprites"):
        schema = site / "reference" / f"{svc}.json"
        if not schema.is_file():
            problems.append(f"reference/{svc}.json missing (run scripts/export_openapi.py first)")
        else:
            # Route docstrings publish through the schema, so scan it like a page.
            problems += [f"reference/{svc}.json: possible secret {hit!r}"
                         for hit in find_secrets(schema.read_text(encoding="utf-8"))]
        page = site / "reference" / svc / "index.html"
        if not page.is_file():
            problems.append(f"reference/{svc}/index.html missing")
        elif f"'../{svc}.json'" not in page.read_text(encoding="utf-8"):
            problems.append(f"reference/{svc}/index.html does not load '../{svc}.json'")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--docs", type=Path, default=Path("docs/site"))
    parser.add_argument("--site", type=Path, default=Path("site"))
    args = parser.parse_args(argv)
    problems = []
    for md in sorted(args.docs.rglob("*.md")):
        text = md.read_text(encoding="utf-8")
        problems += [f"{md}: absolute link {link!r}" for link in find_absolute_links(text)]
        problems += [f"{md}: possible secret {hit!r}" for hit in find_secrets(text)]
    problems += check_built_site(args.site)
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        return 1
    print("docs site checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
