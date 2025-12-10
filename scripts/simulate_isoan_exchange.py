"""Spin up multiple TorusFlow ISOAN agents and simulate cross-agent exchanges.

This script launches two TorusFlow A2A servers on different local ports,
registers them with the Torus registry server, and exercises the query +
feedback flows end-to-end.
"""


from __future__ import annotations


import dotenv
dotenv.load_dotenv()

import argparse
import asyncio
import contextlib
import json
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Dict, Optional

import requests
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from python_a2a.client.http import A2AClient
from python_a2a.models.task import Task
from python_a2a.server.http import create_flask_app
from torusflow.agent_interface import TorusFlowA2AServer
from torusflow.isoan_agent import ISOANAgent
from torusflow.models import AgentMetadata
from torusflow.network import TorusNetworkClient
from torusflow.state import SharedStateManager
from torusflow.storage import ConversationRepository, SharedStateRepository
from torusflow.telemetry import configure_telemetry
from werkzeug.serving import BaseWSGIServer, make_server


@dataclass
class RunningAgent:
    name: str
    port: int
    server: TorusFlowA2AServer
    isoan: ISOANAgent
    state_manager: SharedStateManager
    http_server: BaseWSGIServer
    thread: threading.Thread

    def shutdown(self) -> None:
        self.http_server.shutdown()
        self.thread.join(timeout=5)


def build_isoan_agent(name: str, port: int, data_dir: Path) -> RunningAgent:
    configure_telemetry(enable_console_exporter=False)
    state_repo = SharedStateRepository(base_dir=data_dir)
    convo_repo = ConversationRepository(base_dir=data_dir)
    state_manager = SharedStateManager(state_repository=state_repo)
    isoan = ISOANAgent(
        state_manager=state_manager,
        conversation_repository=convo_repo,
    )

    server = TorusFlowA2AServer(agent=isoan, url=f"http://127.0.0.1:{port}")
    flask_app = create_flask_app(server)
    http_server = make_server("127.0.0.1", port, flask_app, threaded=True)

    thread = threading.Thread(target=http_server.serve_forever, name=f"{name}-server", daemon=True)
    thread.start()
    wait_until_ready(port)

    return RunningAgent(
        name=name,
        port=port,
        server=server,
        isoan=isoan,
        state_manager=state_manager,
        http_server=http_server,
        thread=thread,
    )


def wait_until_ready(port: int, *, timeout: int = 10) -> None:
    url = f"http://127.0.0.1:{port}/a2a?format=json"
    for _ in range(timeout * 10):
        try:
            response = requests.get(url, timeout=1)
            if response.status_code == 200:
                return
        except requests.RequestException:
            pass
        time.sleep(0.1)
    raise RuntimeError(f"Server on port {port} did not become ready within {timeout}s")


def register_remote_agent(agent_name: str, port: int) -> None:
    metadata = AgentMetadata(
        name=agent_name,
        description=f"{agent_name} ISOAN server exposed over HTTP.",
        capabilities=["query", "feedback", "optimizer"],
        endpoint=f"http://127.0.0.1:{port}/a2a",
    )
    network = TorusNetworkClient()
    network.register_agent(metadata)


async def send_task(client: A2AClient, *, text: str, metadata: Optional[Dict[str, object]] = None) -> Task:
    task = Task(
        message={
            "role": "user",
            "content": {"type": "text", "text": text},
        },
        metadata=metadata or {},
    )
    return await client.send_task_async(task)


def format_task(task: Task) -> str:
    return json.dumps(
        {
            "id": task.id,
            "status": task.status.state.value if task.status else None,
            "metadata": task.metadata,
            "artifacts": task.artifacts,
        },
        indent=2,
    )


def orchestrate_exchange(alpha: RunningAgent, beta: RunningAgent) -> None:
    register_remote_agent("ISOAN Alpha", alpha.port)
    register_remote_agent("ISOAN Beta", beta.port)

    catalog = TorusNetworkClient().list_agents()
    available = set(catalog.keys())

    alpha.state_manager.refresh_from_network()
    alpha_allowed = [name for name in ("ISOAN Beta",) if name in available]
    alpha.state_manager.update_access_policy(
        whitelist=alpha_allowed,
        blacklist=None,
        static_agent_list=True,
    )
    alpha.state_manager.set_accessible_agents(alpha_allowed)
    beta.state_manager.refresh_from_network()
    # Avoid mutual recursion loops by keeping Beta's accessible list empty.
    beta.state_manager.update_access_policy(
        whitelist=[],
        blacklist=None,
        static_agent_list=True,
    )
    beta.state_manager.set_accessible_agents([])

    alpha_client = A2AClient(f"http://127.0.0.1:{alpha.port}/a2a", timeout=600)
    beta_client = A2AClient(f"http://127.0.0.1:{beta.port}/a2a", timeout=600)

    print("=== Querying ISOAN Alpha ===")
    query_task = asyncio.run(
        send_task(
            alpha_client,
            text="Please summarize any news headlines you can access.",
            metadata={"type": "query"},
        )
    )
    print(format_task(query_task))

    conversation_id = query_task.metadata.get("conversation_id", "")
    if not conversation_id:
        raise RuntimeError("Alpha response missing conversation_id metadata")

    print("\n=== Providing feedback to ISOAN Alpha ===")
    feedback_task = asyncio.run(
        send_task(
            alpha_client,
            text="Your previous summary missed the market update.",
            metadata={
                "type": "feedback",
                "conversation_id": conversation_id,
                "sender": "ISOAN Beta Optimizer",
            },
        )
    )
    print(format_task(feedback_task))

    print("\n=== Querying ISOAN Beta ===")
    beta_task = asyncio.run(
        send_task(
            beta_client,
            text="Provide a short status update in one sentence.",
            metadata={"type": "query"},
        )
    )
    print(format_task(beta_task))

    print("\nSimulation complete. Inspect the JSON above for traces and responses.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulate TorusFlow ISOAN exchanges")
    parser.add_argument("--alpha-port", type=int, default=6100, help="Port for the Alpha agent")
    parser.add_argument("--beta-port", type=int, default=6200, help="Port for the Beta agent")
    parser.add_argument(
        "--torus-url",
        type=str,
        default=os.getenv("TORUSFLOW_TORUS_URL", ""),
        help="Base URL for the Torus registry server (e.g. http://127.0.0.1:7300).",
    )
    args = parser.parse_args()

    if not args.torus_url:
        raise RuntimeError("Set TORUSFLOW_TORUS_URL or pass --torus-url to use the registry server.")
    os.environ["TORUSFLOW_TORUS_URL"] = args.torus_url

    with TemporaryDirectory(prefix="torusflow-alpha-") as alpha_dir, TemporaryDirectory(prefix="torusflow-beta-") as beta_dir:
        alpha_agent = build_isoan_agent("alpha", args.alpha_port, Path(alpha_dir))
        beta_agent = build_isoan_agent("beta", args.beta_port, Path(beta_dir))

        try:
            orchestrate_exchange(alpha_agent, beta_agent)
        finally:
            with contextlib.suppress(Exception):
                alpha_agent.shutdown()
            with contextlib.suppress(Exception):
                beta_agent.shutdown()


if __name__ == "__main__":
    main()
