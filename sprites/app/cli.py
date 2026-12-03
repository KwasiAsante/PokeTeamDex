"""Logging for the command-line tools (#406): ``python -m app.importers``,
``app.index`` and ``app.lookup``.

``run_cli`` sets up logging without stdout (the terminal keeps the tool's
own output), so a run goes to ``<LOG_DIR>/poketeamdex-sprites-cli.log`` and,
with ``LOKI_URL``, Loki (``job="cli"``). Each run logs its command line, then
its exit code and duration, or its traceback if it crashed.

Commands that change something (import, prune, index build, prefs load)
print through ``echo``, which also logs the line; read-only commands
(status, unmatched, coverage, show, resolve, export, snapshot) only print,
so their reports don't fill the logs.
"""

from __future__ import annotations

import logging
import sys
import time
from typing import Callable

from app.config import Settings
from app.logs import setup_logging

logger = logging.getLogger("app.cli")


def echo(msg: str, *, err: bool = False, level: int | None = None) -> None:
    """Print a line and log it: stdout lines as info, stderr lines as
    warnings, or errors when they start with ``error`` (``level`` overrides)."""
    print(msg, file=sys.stderr if err else sys.stdout, flush=True)
    if level is None:
        level = (logging.ERROR if msg.startswith("error") else logging.WARNING) if err else logging.INFO
    logger.log(level, "%s", msg)


def run_cli(prog: str, main: Callable[[list[str] | None, Settings | None], int],
            argv: list[str] | None = None) -> int:
    """Run a tool's ``main`` with logging; returns its exit code."""
    argv = sys.argv[1:] if argv is None else argv
    settings = Settings()
    setup_logging(settings, cli=True)
    command = " ".join([prog, *argv])
    logger.info("%s: started", command)
    start = time.monotonic()
    try:
        code = main(argv, settings)
    except SystemExit as exc:  # argparse: --help (0) or a usage error (2)
        code = exc.code if isinstance(exc.code, int) else 1
        if code:
            logger.warning("%s: usage error", command)
        raise
    except KeyboardInterrupt:
        logger.warning("%s: interrupted after %.1fs", command, time.monotonic() - start)
        raise
    except BaseException:
        logger.exception("%s: crashed after %.1fs", command, time.monotonic() - start)
        raise
    logger.log(logging.INFO if code == 0 else logging.WARNING, "%s: exit %d after %.1fs",
               command, code, time.monotonic() - start)
    return code
