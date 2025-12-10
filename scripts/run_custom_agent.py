"""Launch a TorusFlow agent with custom tools and configuration overrides."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict

from langchain_core.tools import Tool
import dotenv

dotenv.load_dotenv()

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from python_a2a import run_server

from torusflow.agent_interface import TorusFlowA2AServer
from torusflow.isoan_agent import ISOANAgent


def build_runner_tools() -> list[Tool]:
    def diagnostics(_: str) -> str:
        return "Runner diagnostics: cache healthy, telemetry steady."

    return [
        Tool(
            name="runner_diagnostics",
            description="Return a quick diagnostic summary for the Runner.",
            func=diagnostics,
        )
    ]


def build_optimizer_tools() -> list[Tool]:
    def summarise_history(limit: str = "3") -> str:
        return f"Review the last {limit} conversations for recurring issues."

    return [
        Tool(
            name="optimizer_history_hint",
            description="Suggest how many conversations to review next.",
            func=summarise_history,
        )
    ]


def main() -> None:
    config_overrides: Dict[str, Any] = {
        "agent": {
            "name": "Custom ISOAN",
            "description": "ISOAN instance with bespoke diagnostics tools.",
            "version": "1.0.0",
        },
        "models": {
            "runner": "openai:gpt-5-mini",
            "optimizer": "openai:gpt-5-mini",
            "runner_kwargs": {"temperature": 0.2},
            "optimizer_kwargs": {"temperature": 0.1},
        },
        "state": {
            "guidance": "Always report diagnostic findings before final answers.",
            "accessible_agents": "News Agent, Knowledge Agent",
            "whitelist": "Knowledge Agent",
        },
        "scheduler": {
            "heartbeat_interval": 180,
        },
    }

    isoan = ISOANAgent(
        config_overrides=config_overrides,
        runner_extra_tools=build_runner_tools(),
        optimizer_extra_tools=build_optimizer_tools(),
    )

    server = TorusFlowA2AServer(agent=isoan, url="http://127.0.0.1:7100")

    print("Serving custom ISOAN on port 7100. Press Ctrl+C to exit.")
    run_server(server, port=7100)


if __name__ == "__main__":
    main()
