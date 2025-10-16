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

from torusflow.isoan_agent import ISOANAgent



def main() -> None:
    config_overrides = {
        "agent": {
            "name": "Research Scout",
            "description": "Root agent tuned for telemetry investigations.",
            "version": "1.2.0",
        },
        "models": {
            "runner": "openai:gpt-4o-mini",
            "optimizer": "openai:gpt-4o-mini",
            "runner_kwargs": {"temperature": 0.25},
            "optimizer_kwargs": {"temperature": 0.15},
        },
        "state": {
            "guidance": "Prioritise concise summaries and highlight anomalies.",
            "accessible_agents": "News Agent, Knowledge Agent",
            "whitelist": "News Agent",
            "blacklist": "Weather Agent",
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
