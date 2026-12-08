from uuid import UUID

import pytest
from app.core.security import create_access_token
from app.main import _validated_request_id, app
from fastapi.testclient import TestClient


@pytest.fixture
def client():
    return TestClient(app)


def test_api_root(client):
    response = client.get("/api/v1")
    assert response.status_code == 200
    assert response.json()["service"] == "erp03"


def test_healthz(client):
    response = client.get("/api/v1/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.headers["X-Request-ID"]


def test_request_id_is_preserved_when_valid(client):
    request_id = "trace-2026.12:abc_1"
    response = client.get("/api/v1/healthz", headers={"X-Request-ID": request_id})

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == request_id


def test_request_id_is_replaced_when_too_long(client):
    invalid_request_id = "x" * 129
    response = client.get(
        "/api/v1/healthz", headers={"X-Request-ID": invalid_request_id}
    )

    assert response.status_code == 200
    generated_request_id = response.headers["X-Request-ID"]
    assert generated_request_id != invalid_request_id
    UUID(hex=generated_request_id)


@pytest.mark.parametrize(
    "invalid_request_id",
    [None, "", "contains spaces", "x" * 129, "bad\\r\\nheader", "ümlaut"],
)
def test_invalid_request_ids_are_regenerated(invalid_request_id):
    generated_request_id = _validated_request_id(invalid_request_id)

    assert generated_request_id != invalid_request_id
    UUID(hex=generated_request_id)


def test_unknown_route_is_404(client):
    response = client.get("/api/v1/does-not-exist")
    assert response.status_code == 404


def test_metrics_requires_authentication(client):
    """METRICS-1: /metrics must not be served unauthenticated."""
    response = client.get("/metrics")
    assert response.status_code == 401
    assert response.json()["detail"] == "Authentication required"


def test_metrics_rejects_invalid_token(client):
    response = client.get("/metrics", headers={"Authorization": "Bearer not-a-valid-token"})
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid or expired access token"


def test_metrics_accepts_valid_token(client):
    token = create_access_token(
        user_id=UUID("12345678-1234-1234-1234-123456789abc"),
        business_id=UUID("12345678-1234-1234-1234-123456789abd"),
        branch_id=None,
        expires_minutes=30,
    )
    response = client.get("/metrics", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
