"""Thin wrapper around the Torus Network bindings."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional

from torusflow import fake_torus
from torusflow.models import AgentMetadata
from torusflow.telemetry import (
    configure_telemetry,
    get_tracer,
    inject_trace_headers,
)


@dataclass
class AgentInvocationResult:
    agent: str
    payload: Any
    metadata: Dict[str, Any]


class TorusNetworkClient:
    """Provides access to the Torus agent directory and utilities."""

    def __init__(self) -> None:
        configure_telemetry()
        self._tracer = get_tracer("torusflow.network")

    def list_agents(self) -> Dict[str, AgentMetadata]:
        with self._tracer.start_as_current_span("torus.list_agents"):
            catalog = fake_torus.list_agents()
        return {
            name: AgentMetadata.from_dict({"name": name, **payload})
            for name, payload in catalog.items()
        }

    def set_agent_weight(self, agent_name: str, weight: float) -> None:
        with self._tracer.start_as_current_span("torus.set_agent_weight") as span:
            span.set_attribute("agent", agent_name)
            span.set_attribute("weight", weight)
            fake_torus.set_agent_weight(agent_name, weight)

    def invoke_agent(self, agent_name: str, payload: Dict[str, Any]) -> AgentInvocationResult:
        payload_with_context = dict(payload)
        carrier = inject_trace_headers()
        if carrier:
            payload_with_context.setdefault("telemetry", carrier)
        print('Payload with context:', payload_with_context)
        with self._tracer.start_as_current_span("torus.invoke_agent") as span:
            span.set_attribute("agent", agent_name)
            response, metadata = fake_torus.invoke_agent(agent_name, payload_with_context)
            span.set_attribute("response.size", len(str(response)))
        return AgentInvocationResult(agent=agent_name, payload=response, metadata=metadata)

    def log_feedback(self, agent_name: str, message: str, *, source: str) -> None:
        with self._tracer.start_as_current_span("torus.log_feedback") as span:
            span.set_attribute("agent", agent_name)
            span.set_attribute("source", source)
            fake_torus.record_feedback(agent_name, message, source=source)

    def register_agent(
        self,
        metadata: AgentMetadata,
        handler: Optional[Callable[[Dict[str, Any]], Any]] = None,
    ) -> None:
        with self._tracer.start_as_current_span("torus.register_agent") as span:
            span.set_attribute("agent", metadata.name)
            fake_torus.register_agent(metadata.to_dict(), handler)

    def get_emissions(self, agent_id: str) -> float:
        with self._tracer.start_as_current_span("torus.get_emissions") as span:
            span.set_attribute("agent", agent_id)
            return fake_torus.get_emissions(agent_id)

    def get_emission_distribution(self, agent_id: str) -> Dict[str, float]:
        with self._tracer.start_as_current_span("torus.get_emission_distribution") as span:
            span.set_attribute("agent", agent_id)
            return fake_torus.get_emissions_distribution(agent_id)

    def update_emission_distribution(self, agent_id: str, distribution: Dict[str, float]) -> None:
        with self._tracer.start_as_current_span("torus.update_emission_distribution") as span:
            span.set_attribute("agent", agent_id)
            fake_torus.update_emissions_distribution(agent_id, distribution)
