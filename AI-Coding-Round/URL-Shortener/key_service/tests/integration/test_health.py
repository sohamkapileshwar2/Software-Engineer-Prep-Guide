from fastapi.testclient import TestClient

from app.main import create_app


def test_t1_5_health_returns_ok(settings):
    with TestClient(create_app(settings)) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
