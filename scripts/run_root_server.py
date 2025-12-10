"""Entry point for running the TorusFlow root probe server."""

from __future__ import annotations

import signal
import sys
import time
from pathlib import Path

import dotenv

dotenv.load_dotenv()

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from torusflow.root_server import RootProbeServer

DEFAULT_QUERIES = [
    {
        "id": "telemetry-status",
        "prompt": "Provide a concise summary of the last telemetry observations and optimiser actions.",
    },
    {
        "id": "guidance-check",
        "prompt": "Review current guidance and suggest any necessary adjustments given recent activity.",
    },
]


def main() -> None:
    server = RootProbeServer(queries=DEFAULT_QUERIES)
    server.start()
    print("Root probe server running. Press Ctrl+C to stop.")

    stop = False

    def _handle_sigint(_sig, _frame):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGINT, _handle_sigint)
    signal.signal(signal.SIGTERM, _handle_sigint)

    try:
        while not stop:
            time.sleep(1)
    finally:
        server.stop()


if __name__ == "__main__":
    main()
