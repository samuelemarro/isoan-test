# Testing TorusFlow Locally

The repository ships with helper scripts under `scripts/` to exercise common
flows without wiring TorusFlow into a larger stack.

## `simulate_isoan_exchange.py`

Spin up two ISOAN agents on separate ports and run a full query → feedback loop.
This is useful for validating telemetry output and ensuring configuration files
are honoured end-to-end.

```
venv/bin/python	scripts/simulate_isoan_exchange.py --alpha-port 6201 --beta-port 6202
```

## `state_scenarios.py`

Manipulates the shared state directly to demonstrate weight adjustments and
accessible agent management.

The script:

1. Prints the initial agent catalogue and weights.
2. Boosts the weight of the News Agent and reduces the Weather Agent weight.
3. Switches the accessible agent roster.
4. Registers a temporary agent with the fake Torus network, refreshes state,
   then drops it again.
5. Runs a sample query through `ISOANAgent` so you can observe the impact of the
   changes.

```
venv/bin/python scripts/state_scenarios.py
```

Feel free to fork these scripts to simulate more complex behaviours (e.g.
feedback cascades, guidance updates). They intentionally avoid network calls
beyond the in-memory `fake_torus` module so they run quickly in development
environments.

## `run_root_server.py`

Starts the telemetry-aware root probe server which periodically sends fixed
queries to the canonical ISOAN agent, stores the responses, and triggers
heartbeat maintenance.

```
venv/bin/python scripts/run_root_server.py
```

Edit `DEFAULT_QUERIES` inside the script to adjust the probe prompts or use
environment variables to point at a different configuration.

## `advanced_isoan_scenarios.py`

Runs a sequence of queries with configuration overrides, then exercises the
Optimizer history tools (search, sampling, annotation) to demonstrate how stored
conversations can inform guidance updates.

```
venv/bin/python scripts/advanced_isoan_scenarios.py
```

## `run_custom_agent.py`

Launches a bespoke ISOAN instance wired with custom LangChain tools and
configuration overrides, served through the python-a2a HTTP wrapper.

```
venv/bin/python scripts/run_custom_agent.py
```
