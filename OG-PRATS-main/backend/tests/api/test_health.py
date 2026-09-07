"""API smoke tests for the bootstrap health contract."""

from fastapi.testclient import TestClient

from app.main import app


def test_liveness_returns_standard_success_envelope() -> None:
    """The liveness endpoint remains available without external dependencies."""

    response = TestClient(app).get("/api/v1/health/live")

    assert response.status_code == 200
    assert response.json() == {
        "success": True,
        "message": "Service is live.",
        "data": {"status": "ok", "service": "cms-backend"},
    }


def test_readiness_returns_standard_success_envelope() -> None:
    """Bootstrap readiness explicitly reports process-only readiness."""

    response = TestClient(app).get("/api/v1/health/ready")

    assert response.status_code == 200
    assert response.json()["success"] is True
    assert response.json()["data"]["status"] == "ok"
