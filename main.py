"""Entry point for running the TorusFlow ISOAN agent server."""

from __future__ import annotations

import os
from contextlib import nullcontext

from python_a2a import run_server

from torusflow.agent_interface import TorusFlowA2AServer
from torusflow.telemetry import configure_telemetry, get_tracer, record_event


def main() -> None:
    port = int(os.environ.get("TORUSFLOW_PORT", "5000"))
    url = os.environ.get("TORUSFLOW_AGENT_URL", f"http://localhost:{port}")
    configure_telemetry()
    tracer = get_tracer("torusflow.main")
    span_cm = tracer.start_as_current_span("server.init") if tracer else nullcontext()
    with span_cm:
        record_event("server.start", {"port": port, "url": url})

    server = TorusFlowA2AServer(url=url)
    run_server(server, port=port)


if __name__ == "__main__":
    main()
