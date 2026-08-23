from contextvars import ContextVar, Token
from dataclasses import dataclass
import json
import logging
import re
import time
import uuid

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from app.observability.metrics import request_metrics


TRACE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{8,128}$")
logger = logging.getLogger("weouc.request")


@dataclass(frozen=True)
class RequestContext:
    trace_id: str
    tenant_id: str | None = None
    user_id: str | None = None


_request_context: ContextVar[RequestContext | None] = ContextVar(
    "request_context", default=None
)


def get_request_context() -> RequestContext | None:
    return _request_context.get()


def get_trace_id() -> str | None:
    context = get_request_context()
    return context.trace_id if context else None


def _trace_id_from_request(request: Request) -> str:
    candidate = request.headers.get("X-Trace-Id", "").strip()
    if candidate and TRACE_ID_PATTERN.fullmatch(candidate):
        return candidate
    return f"tr_{uuid.uuid4().hex}"


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        context = RequestContext(
            trace_id=_trace_id_from_request(request),
            tenant_id=request.headers.get("X-Tenant-Id"),
            user_id=request.headers.get("X-User-Id"),
        )
        token: Token = _request_context.set(context)
        request.state.request_context = context
        started_at = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Trace-Id"] = context.trace_id
            response.headers["X-API-Version"] = "1"
            return response
        finally:
            duration_ms = round((time.perf_counter() - started_at) * 1000, 3)
            request_metrics.record(status_code=status_code, duration_ms=duration_ms)
            logger.info(json.dumps({
                "event": "http_request",
                "trace_id": context.trace_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": status_code,
                "duration_ms": duration_ms,
            }, ensure_ascii=False))
            _request_context.reset(token)
