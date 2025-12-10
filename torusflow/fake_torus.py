"""Torus Network bindings backed by the registry server."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, Tuple

_TORUS_URL_ENV = "TORUSFLOW_TORUS_URL"
_TORUS_TIMEOUT_ENV = "TORUSFLOW_TORUS_TIMEOUT"
_A2A_TIMEOUT_ENV = "TORUSFLOW_A2A_TIMEOUT"


def _torus_url() -> str:
    url = os.getenv(_TORUS_URL_ENV, "").strip()
    if not url:
        raise RuntimeError("TORUSFLOW_TORUS_URL must be set to use the Torus registry server.")
    return url[:-1] if url.endswith("/") else url


def _torus_timeout() -> float:
    raw = os.getenv(_TORUS_TIMEOUT_ENV, "5").strip()
    try:
        return float(raw)
    except ValueError:
        return 5.0


def _a2a_timeout() -> int:
    raw = os.getenv(_A2A_TIMEOUT_ENV, "600").strip()
    try:
        return int(float(raw))
    except ValueError:
        return 600


_A2A_CLIENTS: Dict[str, object] = {}


def _get_a2a_client(endpoint: str):
    client = _A2A_CLIENTS.get(endpoint)
    if client is not None:
        return client
    from python_a2a.client.http import A2AClient

    client = A2AClient(endpoint, timeout=_a2a_timeout())
    _A2A_CLIENTS[endpoint] = client
    return client


def _request_json(method: str, url: str, payload: Dict[str, Any] | None = None) -> Any:
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Accept", "application/json")
    if payload is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=_torus_timeout()) as response:
            body = response.read().decode("utf-8")
            if not body:
                return None
            return json.loads(body)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8")
        raise RuntimeError(f"Torus server error {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Unable to reach Torus server: {exc}") from exc


def _server_request(method: str, path: str, payload: Dict[str, Any] | None = None) -> Any:
    url = f"{_torus_url()}{path}"
    return _request_json(method, url, payload)


def _extract_text(payload: Any) -> str:
    if isinstance(payload, dict):
        message = payload.get("message")
        if isinstance(message, dict):
            content = message.get("content")
            if isinstance(content, dict):
                text = content.get("text")
                if text is not None:
                    return str(text)
            if "text" in message:
                return str(message.get("text", ""))
        if message is not None:
            return str(message)
        if "text" in payload:
            return str(payload.get("text", ""))
        return json.dumps(payload)
    if payload is None:
        return ""
    return str(payload)


def _extract_task_text(task_payload: Any) -> str:
    if isinstance(task_payload, dict) and "task" in task_payload:
        task_payload = task_payload.get("task")
    if isinstance(task_payload, dict):
        artifacts = task_payload.get("artifacts") or []
        for artifact in artifacts:
            parts = artifact.get("parts") if isinstance(artifact, dict) else None
            if not parts:
                continue
            for part in parts:
                if isinstance(part, dict) and part.get("type") == "text":
                    return str(part.get("text", ""))
        message = task_payload.get("message")
        if isinstance(message, dict):
            content = message.get("content")
            if isinstance(content, dict) and "text" in content:
                return str(content.get("text", ""))
    return json.dumps(task_payload) if task_payload is not None else ""


def _invoke_a2a(endpoint: str, payload: Dict[str, Any]) -> str:
    from python_a2a.models.task import Task

    message_text = _extract_text(payload)
    metadata: Dict[str, Any] = {"type": "query"}
    telemetry = payload.get("telemetry") if isinstance(payload, dict) else None
    if isinstance(telemetry, dict) and telemetry:
        metadata["telemetry"] = telemetry
    task = Task(
        message={
            "role": "user",
            "content": {"type": "text", "text": message_text},
        },
        metadata=metadata,
    )
    client = _get_a2a_client(endpoint)
    response_task = client._send_task(task)
    return _extract_task_text(response_task.to_dict())


def register_agent(metadata: Dict[str, Any], handler: Callable[[Dict[str, Any]], Any] | None) -> None:
    name = metadata.get("name")
    if not name:
        raise ValueError("Agent metadata must include a name")
    payload = {
        "name": name,
        "description": metadata.get("description", ""),
        "capabilities": list(metadata.get("capabilities") or []),
        "endpoint": metadata.get("endpoint"),
        "extra": dict(metadata.get("extra") or {}),
    }
    _server_request("POST", "/agents/register", payload)


def list_agents() -> Dict[str, Dict[str, Any]]:
    payload = _server_request("GET", "/agents")
    if not isinstance(payload, dict):
        raise RuntimeError("Unexpected response from Torus server: expected agent catalog.")
    return payload


def set_agent_weight(agent_name: str, weight: float) -> None:
    _server_request(
        "PATCH",
        f"/agents/{urllib.parse.quote(agent_name, safe='')}/weight",
        {"weight": weight},
    )


def invoke_agent(agent_name: str, payload: Dict[str, Any]) -> Tuple[Any, Dict[str, Any]]:
    agent = _server_request("GET", f"/agents/{urllib.parse.quote(agent_name, safe='')}")
    if not isinstance(agent, dict):
        raise RuntimeError("Unexpected response from Torus server: expected agent record.")
    endpoint = agent.get("endpoint")
    if not endpoint:
        raise RuntimeError(f"Agent '{agent_name}' has no endpoint registered.")
    metadata = {
        "weight": agent.get("weight", 1.0),
        "capabilities": agent.get("capabilities", []),
    }
    response = _invoke_a2a(str(endpoint), payload)
    return response, metadata


def record_feedback(agent_name: str, message: str, *, source: str) -> None:
    if not message:
        return
    _server_request(
        "POST",
        "/feedback",
        {"agent": agent_name, "message": message, "source": source},
    )


def feedback_log() -> list[Dict[str, Any]]:
    payload = _server_request("GET", "/feedback")
    if not isinstance(payload, list):
        raise RuntimeError("Unexpected response from Torus server: expected feedback log.")
    return payload


def get_emissions(agent_id: str) -> float:
    payload = _server_request("GET", f"/emissions/{urllib.parse.quote(agent_id, safe='')}")
    if not isinstance(payload, dict):
        raise RuntimeError("Unexpected response from Torus server: expected emission payload.")
    return float(payload.get("total", 0.0))


def get_emissions_distribution(agent_id: str) -> Dict[str, float]:
    payload = _server_request(
        "GET",
        f"/emissions/{urllib.parse.quote(agent_id, safe='')}/distribution",
    )
    if not isinstance(payload, dict):
        raise RuntimeError("Unexpected response from Torus server: expected emission distribution.")
    return dict(payload.get("distribution") or {})


def update_emissions_distribution(agent_id: str, distribution: Dict[str, float]) -> None:
    _server_request(
        "PUT",
        f"/emissions/{urllib.parse.quote(agent_id, safe='')}/distribution",
        {"distribution": distribution},
    )
