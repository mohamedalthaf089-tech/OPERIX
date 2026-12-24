"""Slows down password guessing and floods of messages from people who aren't signed in."""
import math
import threading
import time
from typing import Dict, List

from fastapi import HTTPException, Request, status

from hosting import ON_VERCEL

now = time.monotonic


def visitor_address(request: Request) -> str:
    if ON_VERCEL and "x-real-ip" in request.headers:
        # Every request comes from Vercel itself. It writes the real address here, and visitors can't change it.
        return request.headers["x-real-ip"]
    return request.client.host if request.client else "unknown"


class AttemptLimiter:
    """
    Allows a number of attempts per key within the last so many minutes.
    The counts are kept in memory, so they start again when the backend restarts.
    """

    def __init__(self, limit: int, minutes: int, what: str) -> None:
        self._limit = limit
        self._window = minutes * 60
        self._what = what
        self._attempts: Dict[str, List[float]] = {}
        self._lock = threading.Lock()

    def count(self, key: str) -> None:
        """Count one attempt, or refuse it if there were too many."""
        current = now()
        with self._lock:
            if len(self._attempts) > 10_000:
                self._attempts = {k: times for k, times in self._attempts.items() if current - times[-1] < self._window}
            recent = [t for t in self._attempts.get(key, []) if current - t < self._window]
            if len(recent) >= self._limit:
                seconds = recent[0] + self._window - current
                minutes = math.ceil(seconds / 60)
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Too many {self._what}. Wait {minutes} {'minute' if minutes == 1 else 'minutes'}, then try again.",
                    headers={"Retry-After": str(math.ceil(seconds))},
                )
            self._attempts[key] = [*recent, current]

    def take_back(self, key: str) -> None:
        """Undo the latest count."""
        with self._lock:
            times = self._attempts.get(key, [])[:-1]
            if times:
                self._attempts[key] = times
            else:
                self._attempts.pop(key, None)

    def clear(self, key: str) -> None:
        with self._lock:
            self._attempts.pop(key, None)
