from collections import defaultdict, deque
from threading import Lock
import time

from fastapi import HTTPException, Request

from app.core.config import settings


class SlidingWindowRateLimiter:
    """In-process fallback limiter; replace its storage with Redis in multi-worker deployments."""

    def __init__(self) -> None:
        self._requests: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def allow(self, key: str, *, limit: int, window_seconds: int, now: float | None = None) -> tuple[bool, int]:
        current = time.monotonic() if now is None else now
        with self._lock:
            timestamps = self._requests[key]
            while timestamps and timestamps[0] <= current - window_seconds:
                timestamps.popleft()
            if len(timestamps) >= limit:
                retry_after = max(1, int(window_seconds - (current - timestamps[0])))
                return False, retry_after
            timestamps.append(current)
            return True, 0

    def clear(self) -> None:
        with self._lock:
            self._requests.clear()


chat_rate_limiter = SlidingWindowRateLimiter()


def _client_key(request: Request) -> str:
    # Do not trust X-Forwarded-For without a configured reverse-proxy policy.
    return request.client.host if request.client else "unknown-client"


def enforce_chat_rate_limit(request: Request) -> None:
    if not settings.RATE_LIMIT_ENABLED:
        return
    allowed, retry_after = chat_rate_limiter.allow(
        _client_key(request),
        limit=settings.CHAT_RATE_LIMIT_PER_MINUTE,
        window_seconds=60,
    )
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Too many chat requests",
            headers={"Retry-After": str(retry_after)},
        )
