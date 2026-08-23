from dataclasses import dataclass
from threading import Lock
import time
from typing import Generic, TypeVar


T = TypeVar("T")


@dataclass
class _CacheEntry(Generic[T]):
    expires_at: float
    value: T


class TtlCache(Generic[T]):
    """In-memory cache adapter with an API suitable for a Redis replacement."""

    def __init__(self) -> None:
        self._entries: dict[str, _CacheEntry[T]] = {}
        self._lock = Lock()
        self._hits = 0
        self._misses = 0

    def get(self, key: str) -> T | None:
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                self._misses += 1
                return None
            if entry.expires_at <= now:
                del self._entries[key]
                self._misses += 1
                return None
            self._hits += 1
            return entry.value

    def set(self, key: str, value: T, *, ttl_seconds: int) -> None:
        with self._lock:
            self._entries[key] = _CacheEntry(
                expires_at=time.monotonic() + ttl_seconds,
                value=value,
            )

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    def snapshot(self) -> dict[str, int | float]:
        with self._lock:
            total = self._hits + self._misses
            return {
                "entries": len(self._entries),
                "hits": self._hits,
                "misses": self._misses,
                "hit_rate": round(self._hits / total, 4) if total else 0.0,
            }


rag_cache: TtlCache[list] = TtlCache()
