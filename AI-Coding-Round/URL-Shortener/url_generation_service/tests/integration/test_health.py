from fastapi.testclient import TestClient

from app.main import create_app


def test_t1_1_health_returns_ok(api_settings):
    with TestClient(create_app(api_settings)) as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
