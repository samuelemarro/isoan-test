"""Exercise shared state transitions for TorusFlow ISOAN agents."""

from __future__ import annotations

import dotenv
dotenv.load_dotenv()

from pprint import pprint

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from torusflow.fake_torus import register_agent
from torusflow.isoan_agent import ISOANAgent
from torusflow.state import SharedStateManager


def print_state(title: str, manager: SharedStateManager) -> None:
    state = manager.load_state()
    print(f"\n=== {title} ===")
    print("Accessible agents:", state.accessible_agents)
    print("Weights:")
    for name, weight in state.weights.items():
        print(f"  - {name}: {weight:.2f}")


def main() -> None:
    manager = SharedStateManager()
    print_state("Initial state", manager)

    # Boost News Agent, reduce Weather Agent.
    manager.update_agent_weight("News Agent", 2.5)
    manager.update_agent_weight("Weather Agent", 0.75)
    print_state("After weight adjustments", manager)

    # Restrict accessible agents to emphasise the changes.
    manager.set_accessible_agents(["News Agent", "Knowledge Agent"])
    print_state("Accessible agents narrowed", manager)

    # Register a temporary analytics agent and refresh the catalogue.
    register_agent(
        {
            "name": "Analytics Agent",
            "description": "Summarises telemetry and optimisation metrics.",
            "capabilities": ["analytics", "report"],
        },
        handler=lambda payload: {
            "summary": "Telemetry steady.",
            "input": payload.get("message"),
        },
    )
    manager.refresh_from_network()
    manager.set_accessible_agents(["Analytics Agent", "News Agent"])
    print_state("After introducing Analytics Agent", manager)

    # Run a query using the updated configuration to observe behaviour.
    agent = ISOANAgent(state_manager=manager)
    response = agent.query("Provide a quick status update on telemetry trends.")
    print("\nRunner answer:")
    print(response.answer)
    print("\nTrace snapshot:")
    pprint(response.runner_trace[:2])


if __name__ == "__main__":
    main()
