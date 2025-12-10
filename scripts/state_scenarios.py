"""Exercise shared state transitions for TorusFlow ISOAN agents."""

from __future__ import annotations

import dotenv
dotenv.load_dotenv()

from pprint import pprint
import requests

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from torusflow.isoan_agent import ISOANAgent
from torusflow.network import TorusNetworkClient
from torusflow.state import SharedStateManager


def print_state(title: str, manager: SharedStateManager) -> None:
    state = manager.load_state()
    print(f"\n=== {title} ===")
    print("Accessible agents:", state.accessible_agents)
    print("Weights:")
    for name, weight in state.weights.items():
        print(f"  - {name}: {weight:.2f}")


def _reachable_agents(catalog) -> list[str]:
    reachable: list[str] = []
    for name, metadata in catalog.items():
        endpoint = getattr(metadata, "endpoint", None)
        if not endpoint:
            continue
        try:
            response = requests.get(f"{endpoint}?format=json", timeout=1)
            if response.status_code == 200:
                reachable.append(name)
        except requests.RequestException:
            continue
    return reachable


def main() -> None:
    catalog = TorusNetworkClient().list_agents()
    if not catalog:
        print("No agents registered in the Torus registry server; skipping scenario.")
        return
    reachable = _reachable_agents(catalog)
    agent_names = reachable or list(catalog.keys())
    primary = agent_names[0]
    secondary = agent_names[1] if len(agent_names) > 1 else agent_names[0]
    accessible = reachable[:2] if reachable else []

    manager = SharedStateManager()
    print_state("Initial state", manager)

    # Boost a primary agent and reduce a secondary agent.
    manager.update_agent_weight(primary, 2.5)
    if secondary != primary:
        manager.update_agent_weight(secondary, 0.75)
    print_state("After weight adjustments", manager)

    # Restrict accessible agents to emphasise the changes.
    if accessible:
        manager.set_accessible_agents(accessible)
    else:
        manager.set_accessible_agents([])
    print_state("Accessible agents narrowed", manager)

    # Refresh the catalogue after registry updates.
    manager.refresh_from_network()
    if accessible:
        manager.set_accessible_agents(accessible)
    else:
        manager.set_accessible_agents([])
    print_state("After refreshing catalogue", manager)

    # Run a query using the updated configuration to observe behaviour.
    agent = ISOANAgent(state_manager=manager)
    response = agent.query("Provide a quick status update on telemetry trends.")
    print("\nRunner answer:")
    print(response.answer)
    print("\nTrace snapshot:")
    pprint(response.runner_trace[:2])


if __name__ == "__main__":
    main()
