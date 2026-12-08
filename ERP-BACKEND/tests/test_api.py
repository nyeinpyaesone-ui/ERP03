from uuid import UUID

import pytest
from app.core.config import settings
from app.core.security import create_access_token
from app.main import app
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


def test_unknown_route_is_404(client):
    response = client.get("/api/v1/does-not-exist")
    assert response.status_code == 404


def test_metrics_requires_authentication(client, monkeypatch):
    """METRICS-1: /metrics must not be served unauthenticated."""
    monkeypatch.setattr(settings, "metrics_bearer_token_file", None)
    response = client.get("/metrics")
    assert response.status_code == 401
    assert response.json()["detail"] == "Authentication required"


def test_metrics_rejects_invalid_token(client, monkeypatch):
    monkeypatch.setattr(settings, "metrics_bearer_token_file", None)
    response = client.get("/metrics", headers={"Authorization": "Bearer not-a-valid-token"})
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid or expired access token"


def test_metrics_accepts_valid_token(client, monkeypatch):
    monkeypatch.setattr(settings, "metrics_bearer_token_file", None)
    token = create_access_token(
        user_id=UUID("12345678-1234-1234-1234-123456789abc"),
        business_id=UUID("12345678-1234-1234-1234-123456789abd"),
        branch_id=None,
        expires_minutes=30,
    )
    response = client.get("/metrics", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200


def test_metrics_accepts_dedicated_scrape_token(client, monkeypatch, tmp_path):
    token_file = tmp_path / "metrics-token.txt"
    token_file.write_text("prometheus-test-token\n", encoding="utf-8")
    monkeypatch.setattr(settings, "metrics_bearer_token_file", str(token_file))

    response = client.get(
        "/metrics", headers={"Authorization": "Bearer prometheus-test-token"}
    )

    assert response.status_code == 200


def test_metrics_rejects_erp_jwt_when_scrape_token_is_configured(
    client, monkeypatch, tmp_path
):
    token_file = tmp_path / "metrics-token.txt"
    token_file.write_text("prometheus-test-token\n", encoding="utf-8")
    monkeypatch.setattr(settings, "metrics_bearer_token_file", str(token_file))
    erp_token = create_access_token(
        user_id=UUID("12345678-1234-1234-1234-123456789abc"),
        business_id=UUID("12345678-1234-1234-1234-123456789abd"),
        branch_id=None,
        expires_minutes=30,
    )

    response = client.get("/metrics", headers={"Authorization": f"Bearer {erp_token}"})

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid metrics token"


def test_metrics_fails_closed_when_scrape_token_file_is_missing(client, monkeypatch, tmp_path):
    monkeypatch.setattr(
        settings, "metrics_bearer_token_file", str(tmp_path / "missing-token.txt")
    )

    response = client.get("/metrics", headers={"Authorization": "Bearer arbitrary-token"})

    assert response.status_code == 503
    assert response.json()["detail"] == "Metrics authentication is not configured"
