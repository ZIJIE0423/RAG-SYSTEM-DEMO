import pytest
from fastapi import HTTPException

from app.platform.idempotency import IdempotencyRegistry


def test_idempotency_replays_matching_request() -> None:
    registry = IdempotencyRegistry()
    registry.store("key", '{"value":1}', {"created": True}, ttl_seconds=60)
    assert registry.replay_or_none("key", '{"value":1}') == {"created": True}


def test_idempotency_rejects_key_reuse_for_different_request() -> None:
    registry = IdempotencyRegistry()
    registry.store("key", '{"value":1}', {"created": True}, ttl_seconds=60)
    with pytest.raises(HTTPException) as error:
        registry.replay_or_none("key", '{"value":2}')
    assert error.value.status_code == 409
