"""Demonstrate advanced ISOAN features: config overrides, history search, annotations."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from pprint import pprint

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))



import dotenv
dotenv.load_dotenv()
import requests

from torusflow.isoan_agent import ISOANAgent
from torusflow.network import TorusNetworkClient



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

    config_overrides = {
        "agent": {
            "name": "Research Scout",
            "description": "Root agent tuned for telemetry investigations.",
            "version": "1.2.0",
        },
        "models": {
            "runner": "openai:gpt-5-mini",
            "optimizer": "openai:gpt-5-mini",
            "runner_kwargs": {"temperature": 0.25},
            "optimizer_kwargs": {"temperature": 0.15},
        },
        "state": {
            "guidance": "Prioritise concise summaries and highlight anomalies.",
            "accessible_agents": ", ".join(accessible),
            "whitelist": ", ".join(accessible) if accessible else "",
            "blacklist": "",
            "static_agent_list": "true",
        },
        "scheduler": {
            "heartbeat_interval": 300,
        },
    }

    agent = ISOANAgent(config_overrides=config_overrides)

    prompts = [
        "Summarise recent telemetry-related activity.",
        "List any outstanding optimisation concerns.",
        "Explain how guidance has evolved over time.",
    ]

    conversation_ids = []
    for prompt in prompts:
        response = agent.query(prompt)
        conversation_ids.append(response.conversation_id)
        print("\n--- Prompt ---\n", prompt)
        print("\n--- Answer ---\n", response.answer)

    optimizer = agent._optimizer  # type: ignore[attr-defined]

    print("\n--- Search history for 'guidance' ---")
    result = optimizer._tool_search_history("guidance", limit="3")  # type: ignore[attr-defined]
    print(result)

    first_conversation = conversation_ids[0]
    print(f"\nAnnotating conversation {first_conversation}")
    annotation = optimizer._tool_annotate_conversation(  # type: ignore[attr-defined]
        first_conversation,
        "Flagged for follow-up: review guidance alignment.",
    )
    print(annotation)

    print("\nSampled conversations:")
    samples = optimizer._tool_sample_history("2")  # type: ignore[attr-defined]
    pprint(json.loads(samples))

    agent.heartbeat()


if __name__ == "__main__":
    main()
