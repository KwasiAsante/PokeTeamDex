"""Background imports started from the admin API (#357).

One job at a time: imports already lock per source, and a second request
while one runs is answered 409 rather than queued. The job keeps its log
lines (the last ``MAX_LOG``) and result in memory, so the admin UI (#359)
can poll it; a restart forgets finished jobs, which the imports' own state
files (``imports/<source>.json``) don't.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

from app.config import Settings
from app.importers.run import RunResult, run_imports

MAX_LOG = 500

logger = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Job:
    sources: list[str]
    force: bool
    status: str = "running"  # running | done | failed
    started_at: str = field(default_factory=_now)
    finished_at: str | None = None
    log: list[str] = field(default_factory=list)
    result: RunResult | None = None
    error: str | None = None
    cache_flush: str | None = None
    misc_cache_flush: str | None = None  # #418

    def add(self, line: str) -> None:
        # The job's lines also go to the service log (#406), which outlives a restart.
        logger.info("import %s: %s", "+".join(self.sources), line)
        self.log.append(line)
        del self.log[:-MAX_LOG]

    def to_json(self) -> dict:
        r = self.result
        return {
            "sources": self.sources, "force": self.force, "status": self.status,
            "started_at": self.started_at, "finished_at": self.finished_at,
            "result": None if r is None else {
                "imported": r.imported, "up_to_date": r.up_to_date, "failed": r.failed, "index": r.index},
            "error": self.error, "cache_flush": self.cache_flush, "misc_cache_flush": self.misc_cache_flush,
            "log": self.log,
        }


class ImportJobs:
    def __init__(self, settings: Settings, flush: Callable[[], str], flush_misc: Callable[[], str] | None = None):
        self.settings = settings
        self.flush = flush
        self.flush_misc = flush_misc
        self._lock = threading.Lock()
        self.current: Job | None = None

    def start(self, names: list[str], *, force: bool = False) -> Job:
        """Start a job in a background thread. Raises RuntimeError when one
        is already running."""
        with self._lock:
            if self.current is not None and self.current.status == "running":
                raise RuntimeError(f"an import is already running ({', '.join(self.current.sources)})")
            job = Job(sources=names, force=force)
            self.current = job
        threading.Thread(target=self._run, args=(job,), name="sprite-import", daemon=True).start()
        return job

    def _run(self, job: Job) -> None:
        logger.info("import started: %s%s", ", ".join(job.sources), " (force)" if job.force else "")
        try:
            job.result = run_imports(self.settings, job.sources, force=job.force, log=job.add,
                                     trigger="admin API")
            if job.result.changed:
                # New files mean new URLs for every Pokémon they touch.
                job.cache_flush = self.flush()
                if self.flush_misc is not None:  # misc choices can change too (#418)
                    job.misc_cache_flush = self.flush_misc()
            job.status = "failed" if job.result.failed else "done"
        except Exception as exc:  # an importer bug must still end the job
            logger.exception("import crashed: %s", ", ".join(job.sources))
            job.error = f"{exc.__class__.__name__}: {exc}"
            job.status = "failed"
        finally:
            job.finished_at = _now()
        r = job.result
        if r is not None:
            logger.log(logging.WARNING if job.status == "failed" else logging.INFO,
                       "import %s: imported %s, up to date %s, failed %s, index %s, cache flush %s",
                       job.status, r.imported or "none", r.up_to_date or "none",
                       r.failed or "none", r.index, job.cache_flush or "not needed")

    def wait(self, timeout: float = 30.0) -> Job | None:
        """For tests: block until the current job stops running."""
        deadline = time.monotonic() + timeout
        while self.current is not None and self.current.status == "running" and time.monotonic() < deadline:
            time.sleep(0.02)
        return self.current
