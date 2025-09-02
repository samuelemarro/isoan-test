"""Root probe server that periodically queries ISOAN agents."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Iterable, Mapping, Optional, Sequence

from contextlib import nullcontext

from torusflow.isoan_agent import ISOANAgent
from torusflow.telemetry import configure_telemetry, get_tracer, record_event

_DEFAULT_LOG_PATH = Path("./.torusflow/root_probes.jsonl")


class RootProbeServer:
    """Runs scheduled probes against an ISOAN agent."""

    def __init__(
        self,
        *,
        isoan: Optional[ISOANAgent] = None,
        queries: Optional[Iterable[Mapping[str, str]]] = None,
        interval: Optional[float] = None,
        log_path: Optional[Path] = None,
    ) -> None:
        configure_telemetry()
        self._isoan = isoan or ISOANAgent()
        self._tracer = get_tracer("torusflow.root")
        self._queries = list(queries or [])
        self._interval = interval or self._isoan.heartbeat_interval
        self._log_path = (log_path or _DEFAULT_LOG_PATH).expanduser()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run_loop, name="root-probe", daemon=True)

    def start(self) -> None:
        """Start the background probe loop."""
        if not self._queries:
            raise ValueError("RootProbeServer requires at least one probe query")
        self._thread.start()

    def stop(self) -> None:
        """Stop the background loop and wait for completion."""
        self._stop.set()
        self._thread.join(timeout=self._interval + 1)

    def run_once(self) -> None:
        """Execute a single probe cycle."""
        span_cm = (
            self._tracer.start_as_current_span("root.probe_cycle")
            if self._tracer
            else nullcontext(None)
        )
        with span_cm:
            results = []
            for probe in self._queries:
                prompt = probe.get("prompt")
                probe_id = probe.get("id") or prompt[:32]
                if not prompt:
                    continue
                response = self._isoan.query(prompt, metadata={"probe_id": probe_id})
                record = {
                    "probe_id": probe_id,
                    "prompt": prompt,
                    "conversation_id": response.conversation_id,
                    "answer": response.answer,
                    "runner_trace_size": len(response.runner_trace),
                    "optimizer_trace_size": len(response.optimizer_trace),
                    "timestamp": time.time(),
                }
                results.append(record)
                record_event(
                    "root.probe",
                    {
                        "probe_id": probe_id,
                        "conversation_id": response.conversation_id,
                        "answer_size": len(response.answer),
                    },
                )
            if results:
                self._persist(results)
            # Run optimizer maintenance after probes
            outcome = self._isoan.heartbeat()
            record_event(
                "root.heartbeat",
                {"optimizer_trace_size": len(outcome.trace)},
            )

    # Internal helpers -----------------------------------------------------
    def _run_loop(self) -> None:
        while not self._stop.is_set():
            start = time.time()
            self.run_once()
            elapsed = time.time() - start
            remaining = max(0.0, self._interval - elapsed)
            if self._stop.wait(remaining):
                break

    def _persist(self, results: Sequence[Mapping[str, object]]) -> None:
        self._log_path.parent.mkdir(parents=True, exist_ok=True)
        with self._log_path.open("a", encoding="utf-8") as stream:
            for record in results:
                stream.write(json.dumps(record))
                stream.write("\n")
