"""State management for shared Runner/Optimizer configuration."""

from __future__ import annotations

import threading
from contextlib import nullcontext
from copy import deepcopy
from typing import Callable, Iterable, List, Optional

from torusflow.models import AgentMetadata, SharedAgentState, utcnow
from torusflow.network import TorusNetworkClient
from torusflow.storage import SharedStateRepository
from torusflow.telemetry import configure_telemetry, get_tracer


class SharedStateManager:
    """Manages the shared state with concurrency guarantees."""

    def __init__(
        self,
        state_repository: Optional[SharedStateRepository] = None,
        network_client: Optional[TorusNetworkClient] = None,
        *,
        max_accessible_agents: int = 5,
    ) -> None:
        self._repo = state_repository or SharedStateRepository()
        self._network = network_client or TorusNetworkClient()
        self._max_accessible_agents = max_accessible_agents
        self._lock = threading.RLock()
        configure_telemetry()
        self._tracer = get_tracer("torusflow.state")

    def load_state(self) -> SharedAgentState:
        with self._lock:
            state = self._repo.load()
            if not state.agents:
                self._bootstrap(state)
            return deepcopy(state)

    def load_state_for_runner(self) -> SharedAgentState:
        """Return a sanitized state view for the Runner without weight data."""
        state = self.load_state()
        state.weights = {}
        return state

    def has_persisted_state(self) -> bool:
        return self._repo.has_state()

    def _bootstrap(self, state: SharedAgentState) -> None:
        span_cm = (
            self._tracer.start_as_current_span("state.bootstrap")
            if self._tracer
            else nullcontext(None)
        )
        with span_cm:
            catalog = self._network.list_agents()
            for metadata in catalog.values():
                state.ensure_agent(metadata)
            if not state.guidance:
                state.guidance = "Follow the user guidance and respect network policies."
            if not state.user_guidance:
                state.user_guidance = "Honor the user's intent and constraints supplied at deployment time."
            if not state.description:
                state.description = (
                    "Canonical TorusFlow ISOAN agent composed of Runner and Optimizer mini-agents."
                )
            if not state.accessible_agents:
                state.accessible_agents = list(catalog.keys())[: self._max_accessible_agents]
            state.updated_at = utcnow()
            self._repo.save(state)

    def mutate_state(self, mutator: Callable[[SharedAgentState], None]) -> SharedAgentState:
        span_cm = (
            self._tracer.start_as_current_span("state.mutate")
            if self._tracer
            else nullcontext(None)
        )
        with self._lock, span_cm:
            state = self._repo.load()
            if not state.agents:
                self._bootstrap(state)
            mutator(state)
            state.updated_at = utcnow()
            self._repo.save(state)
            return deepcopy(state)

    def refresh_from_network(self) -> SharedAgentState:
        def _mutator(state: SharedAgentState) -> None:
            catalog = self._network.list_agents()
            known = set(state.agents.keys())
            for name, metadata in catalog.items():
                state.agents[name] = metadata
                state.weights.setdefault(name, 1.0)
                known.discard(name)
            for stale in known:
                state.remove_agent(stale)
            state.accessible_agents = self._resolve_accessible(state, state.accessible_agents)

        return self.mutate_state(_mutator)

    def update_guidance(self, guidance: str) -> SharedAgentState:
        return self.mutate_state(lambda state: setattr(state, "guidance", guidance))

    def update_description(self, description: str) -> SharedAgentState:
        return self.mutate_state(lambda state: setattr(state, "description", description))

    def set_accessible_agents(self, agent_names: Iterable[str]) -> SharedAgentState:
        def _mutator(state: SharedAgentState) -> None:
            state.accessible_agents = self._resolve_accessible(state, list(agent_names))

        return self.mutate_state(_mutator)

    def update_agent_weight(self, agent_name: str, weight: float) -> SharedAgentState:
        def _mutator(state: SharedAgentState) -> None:
            state.weights[agent_name] = float(weight)
            self._network.set_agent_weight(agent_name, weight)

        return self.mutate_state(_mutator)

    def ensure_agent(self, metadata: AgentMetadata) -> SharedAgentState:
        def _mutator(state: SharedAgentState) -> None:
            state.ensure_agent(metadata)
            state.accessible_agents = self._resolve_accessible(state, state.accessible_agents)

        return self.mutate_state(_mutator)

    def get_user_guidance(self) -> str:
        state = self.load_state()
        return state.user_guidance

    def update_user_guidance(self, user_guidance: str) -> SharedAgentState:
        return self.mutate_state(lambda state: setattr(state, "user_guidance", user_guidance))

    def update_access_policy(
        self,
        *,
        whitelist: Optional[Iterable[str]] = None,
        blacklist: Optional[Iterable[str]] = None,
        static_agent_list: Optional[bool] = None,
    ) -> SharedAgentState:
        def _mutator(state: SharedAgentState) -> None:
            if whitelist is not None:
                state.whitelist = [name for name in whitelist if name]
            if blacklist is not None:
                state.blacklist = [name for name in blacklist if name]
            if static_agent_list is not None:
                state.static_agent_list = bool(static_agent_list)
            state.accessible_agents = self._resolve_accessible(state, state.accessible_agents)

        return self.mutate_state(_mutator)

    # Internal helpers -----------------------------------------------------
    def _resolve_accessible(
        self,
        state: SharedAgentState,
        requested: Optional[Iterable[str]] = None,
    ) -> List[str]:
        catalog = set(state.agents.keys())
        whitelist = [name for name in state.whitelist if name in catalog]
        blacklist = {name for name in state.blacklist if name in catalog}

        if state.static_agent_list:
            # When the list is pinned, Runner sees exactly the whitelist minus any blacklisted agents.
            return [name for name in whitelist if name not in blacklist][: self._max_accessible_agents]
        else:
            selected: List[str] = []
            for name in requested or []:
                if name in catalog and name not in blacklist and name not in selected:
                    selected.append(name)
                if len(selected) >= self._max_accessible_agents:
                    break
            for name in whitelist:
                if name not in selected and name not in blacklist:
                    selected.append(name)
                    if len(selected) >= self._max_accessible_agents:
                        break

        filtered = [name for name in selected if name in catalog and name not in blacklist]

        if not filtered:
            for name in whitelist:
                if name not in blacklist:
                    filtered.append(name)
            # If still empty, include first non-blacklisted agents up to max.
            if not filtered:
                for name in state.agents.keys():
                    if name in blacklist or name in filtered:
                        continue
                    filtered.append(name)
                    if len(filtered) >= self._max_accessible_agents:
                        break

        return filtered[: self._max_accessible_agents]
