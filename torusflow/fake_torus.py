"""Local in-memory Torus Network bindings for development and tests."""

from __future__ import annotations

import threading
from typing import Any, Callable, Dict, Tuple

_LOCK = threading.RLock()
_AGENT_REGISTRY: Dict[str, Dict[str, Any]] = {}
_AGENT_WEIGHTS: Dict[str, float] = {}
_AGENT_HANDLERS: Dict[str, Callable[[Dict[str, Any]], Any]] = {}
_FEEDBACK_LOG: list[Dict[str, Any]] = []
_EMISSIONS: Dict[str, float] = {}
_EMISSION_DISTRIBUTIONS: Dict[str, Dict[str, float]] = {}

_DEFAULT_AGENTS: Tuple[Tuple[str, Dict[str, Any], Callable[[Dict[str, Any]], Any]], ...] = (
    (
        "Weather Agent",
        {
            "description": "Provides weather forecasts and historical meteorological summaries.",
            "capabilities": ["weather", "forecast", "historical"],
        },
        lambda payload: {
            "conditions": "sunny",
            "temperature_c": 24,
            "location": payload.get("location", "unknown"),
        },
    ),
    (
        "News Agent",
        {
            "description": "Shares concise news briefs and headlines.",
            "capabilities": ["news", "headlines"],
        },
        lambda payload: {
            "headlines": [
                "Torus Network activates experimental ISOAN cluster",
                "Market update: decentralized optimizers outperform baseline",
            ],
            "topic": payload.get("topic", "general"),
        },
    ),
)


def register_agent(metadata: Dict[str, Any], handler: Callable[[Dict[str, Any]], Any] | None) -> None:
    name = metadata.get("name")
    if not name:
        raise ValueError("Agent metadata must include a name")
    description = metadata.get("description", "")
    capabilities = metadata.get("capabilities") or []
    endpoint = metadata.get("endpoint")
    extra = metadata.get("extra") or {}

    with _LOCK:
        _AGENT_REGISTRY[name] = {
            "description": description,
            "capabilities": list(capabilities),
            "endpoint": endpoint,
            "extra": dict(extra),
        }
        _AGENT_WEIGHTS.setdefault(name, 1.0)
        if handler:
            _AGENT_HANDLERS[name] = handler


def list_agents() -> Dict[str, Dict[str, Any]]:
    with _LOCK:
        return {
            name: {
                **details,
                "weight": _AGENT_WEIGHTS.get(name, 1.0),
            }
            for name, details in _AGENT_REGISTRY.items()
        }


def set_agent_weight(agent_name: str, weight: float) -> None:
    with _LOCK:
        if agent_name not in _AGENT_REGISTRY:
            raise KeyError(f"Unknown agent '{agent_name}'")
        _AGENT_WEIGHTS[agent_name] = float(weight)


def invoke_agent(agent_name: str, payload: Dict[str, Any]) -> Tuple[Any, Dict[str, Any]]:
    with _LOCK:
        handler = _AGENT_HANDLERS.get(agent_name)
        metadata = {
            "weight": _AGENT_WEIGHTS.get(agent_name, 1.0),
            "capabilities": _AGENT_REGISTRY.get(agent_name, {}).get("capabilities", []),
        }
    if handler is None:
        raise KeyError(f"No handler registered for agent '{agent_name}'")
    response = handler(payload)
    return response, metadata


def record_feedback(agent_name: str, message: str, *, source: str) -> None:
    if not message:
        return
    with _LOCK:
        _FEEDBACK_LOG.append({
            "agent": agent_name,
            "message": message,
            "source": source,
        })


def feedback_log() -> list[Dict[str, Any]]:
    with _LOCK:
        return list(_FEEDBACK_LOG)


def get_emissions(agent_id: str) -> float:
    with _LOCK:
        return float(_EMISSIONS.get(agent_id, 0.0))


def get_emissions_distribution(agent_id: str) -> Dict[str, float]:
    with _LOCK:
        return dict(_EMISSION_DISTRIBUTIONS.get(agent_id, {}))


def update_emissions_distribution(agent_id: str, distribution: Dict[str, float]) -> None:
    with _LOCK:
        _EMISSION_DISTRIBUTIONS[agent_id] = {
            str(k): float(v) for k, v in distribution.items()
        }


def _bootstrap_defaults() -> None:
    for name, metadata, handler in _DEFAULT_AGENTS:
        register_agent({"name": name, **metadata}, handler)


_bootstrap_defaults()
