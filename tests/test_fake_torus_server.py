from __future__ import annotations

from typing import Any, Dict, List, Tuple

from torusflow import fake_torus


def _with_torus_env(monkeypatch) -> None:
    monkeypatch.setenv("TORUSFLOW_TORUS_URL", "http://torus.local")


def test_list_agents_uses_server(monkeypatch) -> None:
    _with_torus_env(monkeypatch)
    calls: List[Tuple[str, str, Dict[str, Any] | None]] = []

    def server_request(method: str, path: str, payload: Dict[str, Any] | None = None) -> Any:
        calls.append((method, path, payload))
        if method == "GET" and path == "/agents":
            return {
                "Agent A": {
                    "description": "From server",
                    "capabilities": ["query"],
                    "weight": 1.25,
                }
            }
        raise RuntimeError("Unexpected call")

    monkeypatch.setattr(fake_torus, "_server_request", server_request)

    agents = fake_torus.list_agents()
    assert agents["Agent A"]["description"] == "From server"
    assert calls == [("GET", "/agents", None)]


def test_register_agent_calls_server(monkeypatch) -> None:
    _with_torus_env(monkeypatch)
    calls: List[Tuple[str, str, Dict[str, Any] | None]] = []

    def server_request(method: str, path: str, payload: Dict[str, Any] | None = None) -> Any:
        calls.append((method, path, payload))
        return {"ok": True}

    monkeypatch.setattr(fake_torus, "_server_request", server_request)

    fake_torus.register_agent(
        {
            "name": "Agent B",
            "description": "Test agent",
            "capabilities": ["tools"],
            "endpoint": "http://localhost:7000/a2a",
            "extra": {"region": "test"},
        },
        handler=None,
    )

    assert calls
    assert calls[0][0] == "POST"
    assert calls[0][1] == "/agents/register"
    assert calls[0][2]["name"] == "Agent B"


def test_invoke_agent_uses_server_endpoint(monkeypatch) -> None:
    _with_torus_env(monkeypatch)
    def server_request(method: str, path: str, payload: Dict[str, Any] | None = None) -> Any:
        if method == "GET" and path == "/agents/Agent%20C":
            return {
                "endpoint": "http://localhost:7100/a2a",
                "capabilities": ["query"],
                "weight": 2.0,
            }
        raise RuntimeError("Unexpected call")

    monkeypatch.setattr(fake_torus, "_server_request", server_request)
    monkeypatch.setattr(fake_torus, "_invoke_a2a", lambda endpoint, payload: f"called:{endpoint}")

    response, metadata = fake_torus.invoke_agent("Agent C", {"message": "hello"})

    assert response == "called:http://localhost:7100/a2a"
    assert metadata["weight"] == 2.0
    assert metadata["capabilities"] == ["query"]


def test_update_emissions_distribution_calls_server(monkeypatch) -> None:
    _with_torus_env(monkeypatch)
    calls: List[Tuple[str, str, Dict[str, Any] | None]] = []

    def server_request(method: str, path: str, payload: Dict[str, Any] | None = None) -> Any:
        calls.append((method, path, payload))
        return {"ok": True}

    monkeypatch.setattr(fake_torus, "_server_request", server_request)

    fake_torus.update_emissions_distribution("Agent D", {"model": 0.5, "tokens": 1.5})

    assert calls == [
        ("PUT", "/emissions/Agent%20D/distribution", {"distribution": {"model": 0.5, "tokens": 1.5}})
    ]
