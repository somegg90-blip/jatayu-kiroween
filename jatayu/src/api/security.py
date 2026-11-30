"""Request guards: API key, rate limit, and a cap on concurrent jobs."""

from __future__ import annotations

import secrets
import threading
import time
from collections import defaultdict, deque

from fastapi import Depends, Header, HTTPException, Request, status

from src.api.exceptions import TooManyJobsError
from src.config import Settings, get_settings

_OPEN_ENVIRONMENTS = {"development", "dev", "test", "testing"}

_HITS: dict[str, deque[float]] = defaultdict(deque)
_HITS_LOCK = threading.Lock()

_RUNNING = 0
_RUNNING_LOCK = threading.Lock()


def require_api_key(
    x_api_key: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> None:
    """Require ``X-API-Key`` on mutating routes.

    With no key configured, access is open only in development. Any other
    environment fails closed.
    """
    if not settings.api_key:
        if settings.environment.lower() in _OPEN_ENVIRONMENTS:
            return
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Server is not configured: set JATAYU_API_KEY.",
        )
    if x_api_key is None or not secrets.compare_digest(x_api_key.encode(), settings.api_key.encode()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing or invalid API key.")


def rate_limit(request: Request, settings: Settings = Depends(get_settings)) -> None:
    """Allow ``rate_limit_per_minute`` mutating requests per client address."""
    client = request.client.host if request.client else "unknown"
    now = time.monotonic()
    with _HITS_LOCK:
        hits = _HITS[client]
        while hits and now - hits[0] > 60:
            hits.popleft()
        if len(hits) >= settings.rate_limit_per_minute:
            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Rate limit exceeded.")
        hits.append(now)


def reset_rate_limits() -> None:
    """Forget all recorded requests. Used by tests."""
    with _HITS_LOCK:
        _HITS.clear()


def acquire_job_slot(limit: int) -> None:
    """Reserve a job slot or raise ``TooManyJobsError``."""
    global _RUNNING
    with _RUNNING_LOCK:
        if _RUNNING >= limit:
            raise TooManyJobsError()
        _RUNNING += 1


def release_job_slot() -> None:
    """Free a slot reserved by ``acquire_job_slot``."""
    global _RUNNING
    with _RUNNING_LOCK:
        _RUNNING = max(0, _RUNNING - 1)


guards = [Depends(require_api_key), Depends(rate_limit)]
