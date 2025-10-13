from pathlib import Path

from torusflow.models import AgentMetadata
from torusflow.state import SharedStateManager
from torusflow.storage import SharedStateRepository


class StubNetworkClient:
    def __init__(self, agents: dict[str, AgentMetadata]):
        self._agents = agents
        self.set_calls: list[tuple[str, float]] = []

    def list_agents(self) -> dict[str, AgentMetadata]:
        return self._agents

    def set_agent_weight(self, agent_name: str, weight: float) -> None:
        self.set_calls.append((agent_name, weight))


def test_shared_state_manager_bootstrap_and_persistence(tmp_path):
    agents = {
        "alpha": AgentMetadata(name="alpha", description="Alpha agent"),
        "beta": AgentMetadata(name="beta", description="Beta agent"),
        "gamma": AgentMetadata(name="gamma", description="Gamma agent"),
    }
    repo = SharedStateRepository(base_dir=tmp_path)
    network = StubNetworkClient(agents)
    manager = SharedStateManager(state_repository=repo, network_client=network)

    state = manager.load_state()
    assert state.agents.keys() == agents.keys()
    assert state.guidance
    assert repo.path.exists()

    updated = manager.update_guidance("New guidance")
    assert updated.guidance == "New guidance"

    reload_state = manager.load_state()
    assert reload_state.guidance == "New guidance"


def test_shared_state_manager_weight_updates_call_network(tmp_path):
    agents = {
        "alpha": AgentMetadata(name="alpha", description="Alpha agent"),
    }
    repo = SharedStateRepository(base_dir=tmp_path)
    network = StubNetworkClient(agents)
    manager = SharedStateManager(state_repository=repo, network_client=network)

    manager.update_agent_weight("alpha", 1.5)
    assert ("alpha", 1.5) in network.set_calls

    state = manager.load_state()
    assert state.weights["alpha"] == 1.5
