from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import create_app


def test_health_does_not_need_the_database() -> None:
    with TestClient(create_app()) as client:
        r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "service": "kafium-api"}
    assert len(r.headers["x-request-id"]) >= 8
    assert r.headers["x-content-type-options"] == "nosniff"


def test_unknown_route_is_problem_json_with_request_id() -> None:
    with TestClient(create_app()) as client:
        r = client.get("/api/v1/nope", headers={"X-Request-ID": "test-req-123"})
    assert r.status_code == 404
    assert r.headers["content-type"] == "application/problem+json"
    body = r.json()
    assert body["code"] == "request.not_found"
    assert body["request_id"] == "test-req-123"


def test_invalid_slug_is_rejected_before_touching_the_database() -> None:
    with TestClient(create_app()) as client:
        r = client.get("/api/v1/t/Bad_Slug!/public/profile")
    assert r.status_code == 404
    assert r.json()["code"] == "tenant.not_found"


def test_health_answers_head_for_uptime_monitors() -> None:
    with TestClient(create_app()) as client:
        r = client.head("/health")
    assert r.status_code == 200
    assert r.content == b""
