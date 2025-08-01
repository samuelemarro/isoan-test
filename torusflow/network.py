"""Thin wrapper around the Torus Network bindings."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional

from torusflow import fake_torus
from torusflow.models import AgentMetadata


@dataclass
class AgentInvocationResult:
    agent: str
    payload: Any
    metadata: Dict[str, Any]


class TorusNetworkClient:
    """Provides access to the Torus agent directory and utilities."""

    def list_agents(self) -> Dict[str, AgentMetadata]:
        catalog = fake_torus.list_agents()
        return {
            name: AgentMetadata.from_dict({"name": name, **payload})
            for name, payload in catalog.items()
        }

    def set_agent_weight(self, agent_name: str, weight: float) -> None:
        fake_torus.set_agent_weight(agent_name, weight)

    def invoke_agent(self, agent_name: str, payload: Dict[str, Any]) -> AgentInvocationResult:
        response, metadata = fake_torus.invoke_agent(agent_name, dict(payload))
        return AgentInvocationResult(agent=agent_name, payload=response, metadata=metadata)

    def log_feedback(self, agent_name: str, message: str, *, source: str) -> None:
        fake_torus.record_feedback(agent_name, message, source=source)

    def register_agent(
        self,
        metadata: AgentMetadata,
        handler: Optional[Callable[[Dict[str, Any]], Any]] = None,
    ) -> None:
        fake_torus.register_agent(metadata.to_dict(), handler)

    def get_emissions(self, agent_id: str) -> float:
        return fake_torus.get_emissions(agent_id)

    def get_emission_distribution(self, agent_id: str) -> Dict[str, float]:
        return fake_torus.get_emissions_distribution(agent_id)

    def update_emission_distribution(self, agent_id: str, distribution: Dict[str, float]) -> None:
        fake_torus.update_emissions_distribution(agent_id, distribution)
