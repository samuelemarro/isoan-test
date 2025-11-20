from __future__ import annotations

from fastapi.testclient import TestClient

from torusflow.torus_server import create_app


def test_registry_lifecycle() -> None:
    client = TestClient(create_app())

    response = client.get("/agents")
    assert response.status_code == 200
    assert response.json() == {}

    payload = {
        "name": "Alpha",
        "description": "Primary agent",
        "capabilities": ["query", "feedback"],
        "endpoint": "http://127.0.0.1:6000/a2a",
        "extra": {"tier": "gold"},
    }
    response = client.post("/agents/register", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "Alpha"
    assert data["description"] == "Primary agent"
    assert data["capabilities"] == ["query", "feedback"]
    assert data["endpoint"] == "http://127.0.0.1:6000/a2a"
    assert data["extra"] == {"tier": "gold"}
    assert data["weight"] == 1.0

    response = client.get("/agents/Alpha")
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "Alpha"
    assert data["weight"] == 1.0

    response = client.patch("/agents/Alpha/weight", json={"weight": 2.5})
    assert response.status_code == 200
    assert response.json()["weight"] == 2.5

    response = client.get("/agents")
    assert response.status_code == 200
    catalog = response.json()
    assert "Alpha" in catalog
    assert catalog["Alpha"]["weight"] == 2.5


def test_feedback_and_emissions() -> None:
    client = TestClient(create_app())

    response = client.post(
        "/feedback",
        json={"agent": "Alpha", "message": "All good", "source": "tester"},
    )
    assert response.status_code == 200
    entry = response.json()
    assert entry["agent"] == "Alpha"
    assert entry["message"] == "All good"
    assert entry["source"] == "tester"

    response = client.get("/feedback")
    assert response.status_code == 200
    assert len(response.json()) == 1

    response = client.put(
        "/emissions/Alpha/distribution",
        json={"distribution": {"model": 1.2, "tokens": 0.8}},
    )
    assert response.status_code == 200
    distribution = response.json()["distribution"]
    assert distribution == {"model": 1.2, "tokens": 0.8}

    response = client.get("/emissions/Alpha")
    assert response.status_code == 200
    assert response.json()["total"] == 2.0

    response = client.get("/emissions/Alpha/distribution")
    assert response.status_code == 200
    assert response.json()["distribution"] == {"model": 1.2, "tokens": 0.8}
