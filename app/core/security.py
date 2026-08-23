from dataclasses import dataclass
import base64
import hmac
import hashlib
import json
import time

from fastapi import Header, HTTPException

from app.core.config import settings


@dataclass(frozen=True)
class ServicePrincipal:
    actor_id: str
    scopes: frozenset[str]


@dataclass(frozen=True)
class UserPrincipal:
    tenant_id: str
    user_id: str
    scopes: frozenset[str]


def _verify_service_token(
    *,
    provided_token: str | None,
    configured_token: str,
    actor_id: str,
    scopes: frozenset[str],
) -> ServicePrincipal:
    if not configured_token:
        raise HTTPException(
            status_code=503,
            detail="Service credential is not configured",
        )
    if not provided_token or not hmac.compare_digest(provided_token, configured_token):
        raise HTTPException(status_code=401, detail="Invalid service credential")
    return ServicePrincipal(actor_id=actor_id, scopes=scopes)


def require_integration_principal(
    token: str | None = Header(default=None, alias="X-Integration-Token"),
) -> ServicePrincipal:
    return _verify_service_token(
        provided_token=token,
        configured_token=settings.INTEGRATION_TOKEN,
        actor_id="integration-client",
        scopes=frozenset({"course_data:read", "course_data:write"}),
    )


def require_admin_principal(
    token: str | None = Header(default=None, alias="X-Admin-Token"),
) -> ServicePrincipal:
    return _verify_service_token(
        provided_token=token,
        configured_token=settings.ADMIN_TOKEN,
        actor_id="admin-api-client",
        scopes=frozenset({"admin:read", "knowledge:review", "knowledge:publish"}),
    )


def _base64url_encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _base64url_decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def issue_user_token(
    *,
    tenant_id: str,
    user_id: str,
    scopes: set[str] | frozenset[str] | None = None,
    ttl_seconds: int = 3600,
    now: int | None = None,
) -> str:
    if not settings.USER_AUTH_SECRET:
        raise RuntimeError("USER_AUTH_SECRET is not configured")
    issued_at = int(time.time() if now is None else now)
    payload = {
        "tenant_id": tenant_id,
        "user_id": user_id,
        "scopes": sorted(scopes or {"student:read", "student:write"}),
        "iat": issued_at,
        "exp": issued_at + ttl_seconds,
    }
    encoded = _base64url_encode(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )
    signature = hmac.new(
        settings.USER_AUTH_SECRET.encode("utf-8"),
        encoded.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{encoded}.{_base64url_encode(signature)}"


def _verify_user_token(token: str) -> UserPrincipal:
    if not settings.USER_AUTH_SECRET:
        raise HTTPException(status_code=503, detail="User authentication is not configured")
    try:
        encoded, supplied_signature = token.split(".", 1)
        expected_signature = hmac.new(
            settings.USER_AUTH_SECRET.encode("utf-8"),
            encoded.encode("ascii"),
            hashlib.sha256,
        ).digest()
        if not hmac.compare_digest(
            _base64url_decode(supplied_signature), expected_signature
        ):
            raise ValueError("signature mismatch")
        payload = json.loads(_base64url_decode(encoded))
        if int(payload["exp"]) <= int(time.time()):
            raise ValueError("token expired")
        return UserPrincipal(
            tenant_id=str(payload["tenant_id"]),
            user_id=str(payload["user_id"]),
            scopes=frozenset(str(scope) for scope in payload.get("scopes", [])),
        )
    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
        raise HTTPException(status_code=401, detail="Invalid or expired user token")


def require_user_principal(
    authorization: str | None = Header(default=None, alias="Authorization"),
    tenant_id: str | None = Header(default=None, alias="X-Tenant-Id"),
    user_id: str | None = Header(default=None, alias="X-User-Id"),
) -> UserPrincipal:
    if settings.REQUIRE_USER_AUTH:
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise HTTPException(status_code=401, detail="Bearer user token is required")
        return _verify_user_token(token)

    if not tenant_id or not user_id:
        raise HTTPException(status_code=401, detail="Demo user headers are required")
    return UserPrincipal(
        tenant_id=tenant_id,
        user_id=user_id,
        scopes=frozenset({"student:read", "student:write"}),
    )


def optional_user_principal(
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> UserPrincipal | None:
    """Require a signed identity in production mode and stay compatible in demo mode."""
    if not settings.REQUIRE_USER_AUTH:
        return None
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status_code=401, detail="Bearer user token is required")
    return _verify_user_token(token)


def enforce_user_identity(
    principal: UserPrincipal | None,
    *,
    tenant_id: str,
    user_id: str | None = None,
) -> tuple[str, str | None]:
    if principal is None:
        return tenant_id, user_id
    if tenant_id != principal.tenant_id:
        raise HTTPException(status_code=403, detail="Tenant does not match authenticated user")
    if user_id is not None and user_id != principal.user_id:
        raise HTTPException(status_code=403, detail="User does not match authenticated user")
    return principal.tenant_id, principal.user_id if user_id is not None else None


def require_scope(principal: UserPrincipal, scope: str) -> None:
    if scope not in principal.scopes:
        raise HTTPException(status_code=403, detail=f"Missing required scope: {scope}")
