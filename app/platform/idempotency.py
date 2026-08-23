from dataclasses import dataclass
import hashlib
from threading import Lock
import time

from fastapi import HTTPException


@dataclass
class _StoredResponse:
    expires_at: float
    request_hash: str
    payload: dict


class IdempotencyRegistry:
    """In-process idempotency registry; use Redis storage for multi-worker deployment."""

    def __init__(self) -> None:
        self._entries: dict[str, _StoredResponse] = {}
        self._lock = Lock()

    @staticmethod
    def _hash(payload: str) -> str:
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def replay_or_none(self, key: str, request_payload: str) -> dict | None:
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            if entry.expires_at <= time.monotonic():
                del self._entries[key]
                return None
            if entry.request_hash != self._hash(request_payload):
                raise HTTPException(
                    status_code=409,
                    detail="Idempotency-Key was already used with a different request payload",
                )
            return entry.payload

    def store(self, key: str, request_payload: str, response_payload: dict, *, ttl_seconds: int) -> None:
        with self._lock:
            self._entries[key] = _StoredResponse(
                expires_at=time.monotonic() + ttl_seconds,
                request_hash=self._hash(request_payload),
                payload=response_payload,
            )

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


integration_idempotency_registry = IdempotencyRegistry()
