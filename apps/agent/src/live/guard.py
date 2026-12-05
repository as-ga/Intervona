"""Enforce interview duration and transcript limits."""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import Callable
from typing import TYPE_CHECKING

from core.logging import get_logger

if TYPE_CHECKING:
    from .state import InterviewUserdata

log = get_logger(__name__)

_WRAP_UP_LINE = (
    "We're at time for this interview, so let's wrap up here. "
    "Thank you — your feedback will be ready shortly."
)

_WRAP_UP_LINES: dict[str, str] = {
    "en": _WRAP_UP_LINE,
    "hinglish": "Interview ka time khatam ho gaya hai. Hum yahin close karte hain — "
                 "aapka detailed feedback jaldi ready ho jayega.",
}


def wrap_up_line(language: str | None) -> str:
    """The closing line for ``language`` (English fallback)."""
    return _WRAP_UP_LINES.get((language or "en").lower(), _WRAP_UP_LINE)


class SessionGuard:
    """End the session at the duration or turn limit."""

    def __init__(
        self,
        session: object,
        userdata: InterviewUserdata,
        *,
        max_duration_sec: float,
        max_turns: int,
        interval_sec: float = 2.0,
        time_fn: Callable[[], float] | None = None,
        wrap_up_line: str | None = None,
    ) -> None:
        self._session = session
        self._ud = userdata
        self._max_duration = float(max_duration_sec)
        self._max_turns = int(max_turns)
        self._interval = interval_sec
        self._time = time_fn or time.monotonic
        self._wrap_up_line = wrap_up_line or _WRAP_UP_LINE
        self._task: asyncio.Task[None] | None = None
        self._started_at: float = 0.0
        self.tripped: bool = False

    def start(self) -> None:
        """Launch the guard as a detached background task (idempotent)."""
        if self._task is None:
            self._started_at = self._time()
            self._task = asyncio.create_task(self._run())

    async def aclose(self) -> None:
        """Stop the guard (idempotent)."""
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    def _limit_reached(self, elapsed: float) -> str | None:
        """Return a human reason if a ceiling is hit, else ``None``."""
        if elapsed >= self._max_duration:
            return f"max duration {self._max_duration:.0f}s reached"
        turns = len(self._ud.transcript)
        if turns >= self._max_turns:
            return f"max turns {self._max_turns} reached"
        return None

    async def _wrap_up(self, reason: str) -> None:
        """Say a closing line (best-effort) then shut the session down gracefully."""
        log.warning("session_guard: %s for %s — wrapping up",
                    reason, self._ud.session_id)
        with contextlib.suppress(Exception):
            # type: ignore[attr-defined]
            await self._session.say(self._wrap_up_line)
        with contextlib.suppress(Exception):
            self._session.shutdown(drain=True)  # type: ignore[attr-defined]

    async def _run(self) -> None:
        try:
            while True:
                reason = self._limit_reached(self._time() - self._started_at)
                if reason is not None:
                    self.tripped = True
                    await self._wrap_up(reason)
                    return
                await asyncio.sleep(self._interval)
        except asyncio.CancelledError:  # pragma: no cover - cancellation path
            raise
        except Exception:
            log.exception("session_guard: watcher error (ignored)")
