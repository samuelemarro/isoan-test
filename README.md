# ISOAN Proof of Concept

This repository is a proof-of-concept implementation of the ISOAN
(Inner/Outer Node) pattern with a Runner/Optimizer agent pair, persistence
helpers, and a python-a2a compatible HTTP surface. The Runner focuses on
answering queries, while the Optimizer adjusts guidance, accessible peers, and
long-term memory by analysing the Runner trace. Supporting modules add a mock
peer network for local experiments, OpenTelemetry instrumentation, and a root
probe scheduler for continuous verification.

## Features
- Runner and Optimizer agents coordinated through `ISOANAgent` with shared state
  and conversation persistence.
- HTTP server adapter that exposes the agent over the python-a2a protocol for
  interoperability with other agents.
- Configurable data directory and JSON-backed repositories for conversations,
  feedback history, and agent state.
- First-class OpenTelemetry integration covering queries, feedback, peer
  network calls, and scheduled root probes.
- Optional oversight LLM pipeline that inspects inbound/outbound text, integrates with configurable policies, and records audit trails (see `docs/oversight.md`).
- Companion scripts under `scripts/` to simulate exchanges, explore state
  management, or run the telemetry-aware root probe loop.

## Requirements
- Python 3.10+
- [uv](https://github.com/astral-sh/uv) for environment and dependency management. Install it via the official installer: `curl -Ls https://astral.sh/uv/install.sh | sh`.
- Any model provider SDKs you plan to use (for example OpenAI or Anthropic clients).

## Quick Start
1. Create the project environment and install dependencies:
   ```bash
   uv sync
   ```
   This creates `.venv/` (if absent) and syncs it with `pyproject.toml` + `uv.lock`.
2. Activate the environment (optional; you can also rely on `uv run` to manage activation automatically):
   ```bash
   source .venv/bin/activate
   ```
3. Provide LLM provider credentials if needed, for example:
   ```bash
   export OPENAI_API_KEY=sk-...
   ```
4. Run the default ISOAN agent HTTP server:
   ```bash
   uv run python main.py
   ```

By default the server listens on port 5000 and advertises
`http://localhost:5000`. Override the port or public URL via environment
variables documented in `docs/configuration.md`.

## Configuration
`ISOANAgent` can load INI-style configuration files referenced by the
configuration environment variable or passed via `config_path`. These files
control display metadata, model selection, state initialisation, and scheduler
settings. See `docs/configuration.md` for the supported keys and an end-to-end
example.

Runtime state and conversation traces are persisted in the local data directory
(overridable via environment configuration). Once persisted, state is only
updated through the optimizer tools or APIs, protecting live adjustments made
by the agent.

## Telemetry
The package configures OpenTelemetry providers on import. Set standard `OTEL_`
variables to route traces and metrics to your backend. Detailed span and event
coverage is documented in `docs/telemetry.md`. Trace context received via
python-a2a is propagated to downstream agents automatically.

## Local Scenarios
The `scripts/` directory contains ready-to-run examples:
- `simulate_isoan_exchange.py` spins up two ISOAN agents and runs a full query →
  feedback loop.
- `state_scenarios.py` demonstrates state mutations, guidance tweaks, and
  persistence behaviour.
- `advanced_isoan_scenarios.py` exercises configuration overrides and optimizer
  history tools.
- `run_root_server.py` launches the telemetry-aware root probe scheduler.
- `run_custom_agent.py` shows how to attach bespoke LangChain tools and config
  overrides before serving via python-a2a.

Invoke the scripts with `python scripts/<name>.py` from the repository root.

## Repository Layout
- `main.py` – entry point that wires the HTTP server adapter into python-a2a.
- Core package directory – ISOAN agent implementation, telemetry utilities,
  persistence, and peer network facades.
- `docs/` – supplementary guides covering configuration, environment variables,
  telemetry, testing, and architecture (see `docs/design/` for maintainer notes).
- `scripts/` – helper programs for local experimentation.
