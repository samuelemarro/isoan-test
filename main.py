"""Entry point for running the TorusFlow ISOAN agent server."""

from __future__ import annotations

import os

from python_a2a import run_server

from torusflow.agent_interface import TorusFlowA2AServer


def main() -> None:
    port = int(os.environ.get("TORUSFLOW_PORT", "5000"))
    url = os.environ.get("TORUSFLOW_AGENT_URL", f"http://localhost:{port}")

    server = TorusFlowA2AServer(url=url)
    run_server(server, port=port)


if __name__ == "__main__":
    main()
