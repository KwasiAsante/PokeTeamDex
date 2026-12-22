"""Write pause for a database switch (#559).

While paused, requests that would write user data (every method but GET,
HEAD and OPTIONS) get ``503`` with ``Retry-After``; the app keeps a failed
push queued and retries it, so nothing is lost. ``pause()`` also waits for
the writes already running to finish, so the database being left is quiet
before anything moves. Paths that never write the database are exempt.
"""

from __future__ import annotations

import asyncio
import logging

from fastapi import Request
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)

RETRY_AFTER_S = 30
READ_METHODS = {"GET", "HEAD", "OPTIONS"}
# Writes that don't touch the database (device logs go to Loki, login only
# reads), and the admin endpoints that run the switch.
EXEMPT_PREFIXES = ("/logs/", "/auth/login", "/admin/")


class WriteGate:
    def __init__(self) -> None:
        self.paused = False
        self.in_flight = 0
        self._idle = asyncio.Event()
        self._idle.set()

    @staticmethod
    def is_write(request: Request) -> bool:
        return request.method not in READ_METHODS and not request.url.path.startswith(EXEMPT_PREFIXES)

    async def pause(self, timeout: float) -> bool:
        """Stop new writes and wait for running ones. False (and writes
        resumed) when they're still running after ``timeout`` seconds."""
        self.paused = True
        try:
            await asyncio.wait_for(self._idle.wait(), timeout)
        except asyncio.TimeoutError:
            self.paused = False
            logger.warning("write pause: %d write(s) still running after %.0f s", self.in_flight, timeout)
            return False
        return True

    def resume(self) -> None:
        self.paused = False

    async def middleware(self, request: Request, call_next):
        if not self.is_write(request):
            return await call_next(request)
        if self.paused:
            return JSONResponse(
                status_code=503,
                content={"detail": "The server is switching databases; try again shortly."},
                headers={
                    "Retry-After": str(RETRY_AFTER_S),
                    # This answers before CORSMiddleware runs.
                    "Access-Control-Allow-Origin": "*",
                    "Access-Control-Allow-Headers": "*",
                    "Access-Control-Allow-Methods": "*",
                },
            )
        # Counted in the same step as the check above (no await between), so
        # pause() can't miss a write that got through.
        self.in_flight += 1
        self._idle.clear()
        try:
            return await call_next(request)
        finally:
            self.in_flight -= 1
            if self.in_flight == 0:
                self._idle.set()


write_gate = WriteGate()
