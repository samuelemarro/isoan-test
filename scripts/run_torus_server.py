"""Launch the minimal Torus registry/emissions server."""

from __future__ import annotations

import os

from torusflow.torus_server import run


def main() -> None:
    host = os.getenv("TORUSFLOW_TORUS_HOST", "127.0.0.1")
    port = int(os.getenv("TORUSFLOW_TORUS_PORT", "7300"))
    run(host=host, port=port)


if __name__ == "__main__":
    main()
