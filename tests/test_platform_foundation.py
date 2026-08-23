from fastapi.testclient import TestClient

from app.governance.pii import redact_pii
from app.core.config import settings
from app.core.security import issue_user_token
from app.database.mysql import Base, engine
from app.main import app
from app.platform.rate_limit import chat_rate_limiter


client = TestClient(app)


def test_trace_id_is_generated_and_returned() -> None:
    response = client.get("/api/v1/capabilities")
    assert response.status_code == 200
    assert response.headers["X-Trace-Id"].startswith("tr_")
    assert response.headers["X-API-Version"] == "1"


def test_valid_caller_trace_id_is_preserved() -> None:
    response = client.get(
        "/api/v1/capabilities",
        headers={"X-Trace-Id": "trace_test_12345"},
    )
    assert response.headers["X-Trace-Id"] == "trace_test_12345"


def test_health_and_request_metrics_are_available() -> None:
    health = client.get("/api/v1/health")
    metrics = client.get("/api/v1/metrics")
    assert health.status_code == 200
    assert health.json()["database"] == "ok"
    assert metrics.status_code == 200
    assert metrics.json()["http"]["request_count"] >= 1
    assert "rag" in metrics.json()["cache"]


def test_invalid_caller_trace_id_is_replaced() -> None:
    response = client.get(
        "/api/v1/capabilities",
        headers={"X-Trace-Id": "bad trace id"},
    )
    assert response.headers["X-Trace-Id"].startswith("tr_")


def test_pii_redaction_preserves_course_context() -> None:
    source = (
        "学号：202412345678，手机号13800138000，邮箱student@example.com，"
        "身份证37020220000101123X，想咨询张老师的人工智能导论。"
    )
    redacted = redact_pii(source)
    assert "202412345678" not in redacted
    assert "13800138000" not in redacted
    assert "student@example.com" not in redacted
    assert "37020220000101123X" not in redacted
    assert "张老师" in redacted
    assert "人工智能导论" in redacted


def test_admin_api_requires_configured_valid_credential(monkeypatch) -> None:
    monkeypatch.setattr(settings, "ADMIN_TOKEN", "test-admin-token")
    missing = client.get("/api/v1/admin/needs/recent")
    invalid = client.get(
        "/api/v1/admin/needs/recent",
        headers={"X-Admin-Token": "wrong-token"},
    )
    assert missing.status_code == 401
    assert invalid.status_code == 401
    assert missing.json()["error"]["code"] == "UNAUTHORIZED"
    assert missing.json()["error"]["trace_id"] == missing.headers["X-Trace-Id"]


def test_unconfigured_integration_credential_fails_closed(monkeypatch) -> None:
    monkeypatch.setattr(settings, "INTEGRATION_TOKEN", "")
    response = client.get("/api/v1/integrations/course-offering-snapshots/1")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert response.json()["error"]["retryable"] is True


def test_signed_user_token_controls_history_identity(monkeypatch) -> None:
    Base.metadata.create_all(bind=engine)
    monkeypatch.setattr(settings, "REQUIRE_USER_AUTH", True)
    monkeypatch.setattr(settings, "USER_AUTH_SECRET", "test-user-auth-secret")
    token = issue_user_token(tenant_id="tenant-a", user_id="student-a")

    missing = client.get("/api/v1/academic-history/records")
    authorised = client.get(
        "/api/v1/academic-history/records",
        headers={
            "Authorization": f"Bearer {token}",
            "X-Tenant-Id": "forged-tenant",
            "X-User-Id": "forged-user",
        },
    )
    tampered = client.get(
        "/api/v1/academic-history/records",
        headers={"Authorization": f"Bearer {token[:-1]}x"},
    )

    assert missing.status_code == 401
    assert authorised.status_code == 200
    assert authorised.json()["tenant_id"] == "tenant-a"
    assert authorised.json()["user_id"] == "student-a"
    assert tampered.status_code == 401


def test_authenticated_user_cannot_cross_tenant_or_user_boundaries(monkeypatch) -> None:
    monkeypatch.setattr(settings, "REQUIRE_USER_AUTH", True)
    monkeypatch.setattr(settings, "USER_AUTH_SECRET", "test-user-auth-secret")
    token = issue_user_token(tenant_id="tenant-a", user_id="student-a")
    headers = {"Authorization": f"Bearer {token}"}

    profile = client.get(
        "/api/v1/student/profile",
        params={"tenant_id": "tenant-a", "user_id": "student-b"},
        headers=headers,
    )
    programmes = client.get(
        "/api/v1/student/programmes",
        params={"tenant_id": "tenant-b"},
        headers=headers,
    )
    planning = client.post(
        "/api/v1/planning/sessions",
        headers=headers,
        json={
            "tenant_id": "tenant-a",
            "user_id": "student-b",
            "snapshot_id": 1,
            "query": "推荐通识选修课",
        },
    )
    catalog = client.get(
        "/api/v1/catalog/offerings/1",
        params={"tenant_id": "tenant-b", "user_id": "student-a"},
        headers=headers,
    )

    assert profile.status_code == 403
    assert programmes.status_code == 403
    assert planning.status_code == 403
    assert catalog.status_code == 403


def test_chat_returns_deterministic_refusal_with_structured_meta(monkeypatch) -> None:
    monkeypatch.setattr(settings, "LLM_PROVIDER", "none")
    response = client.post(
        "/api/v1/chat",
        json={"query": "一门不存在的课程有多少学分？"},
    )
    assert response.status_code == 200
    assert "当前知识库未检索到足够依据" in response.text
    assert '"answer_status": "abstained"' in response.text
    assert '"evidence_items": []' in response.text


def test_chat_rate_limit_returns_retry_after(monkeypatch) -> None:
    chat_rate_limiter.clear()
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "CHAT_RATE_LIMIT_PER_MINUTE", 1)
    first = client.post("/api/v1/chat", json={"query": "不存在的课程有多少学分？"})
    blocked = client.post("/api/v1/chat", json={"query": "不存在的课程有多少学分？"})
    assert first.status_code == 200
    assert blocked.status_code == 429
    assert blocked.headers["Retry-After"]
    assert blocked.json()["error"]["code"] == "RATE_LIMITED"
