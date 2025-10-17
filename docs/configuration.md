# Configuration Guide

TorusFlow can bootstrap its shared state and runtime parameters from an INI-style
`.cfg` file. Provide the path via the `TORUSFLOW_CONFIG` environment variable or
pass `config_path` when instantiating `ISOANAgent`.

```
TORUSFLOW_CONFIG=./example.cfg venv/bin/python main.py
```

## File Structure

The configuration file supports three optional sections.

### `[agent]`

| Key | Description |
|-----|-------------|
| `name` | The A2A-facing agent name exposed through the python-a2a server. |
| `description` | Human readable description reported in the agent card. |
| `version` | Semantic version communicated to peers. |

### `[models]`

| Key | Description |
|-----|-------------|
| `runner` | Model spec string for the Runner (e.g., `openai:gpt-4o-mini`). |
| `optimizer` | Model spec string for the Optimizer. |
| `runner_kwargs` | Optional JSON-serialised mapping of extra kwargs for the Runner LLM (e.g. `{"temperature": 0.3}`). |
| `optimizer_kwargs` | Optional JSON-serialised mapping of extra kwargs for the Optimizer LLM. |

Model spec strings follow the `provider:model` format accepted by
`langchain.chat_models.init_chat_model` (for example `anthropic:claude-3-haiku-20240307`).
Additional keyword arguments can be supplied through the `*_kwargs` entries using JSON syntax.

> ℹ️ Depending on the provider, you may need to export specific environment variables
> (e.g. `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `MISTRAL_API_KEY`). Consult the
> corresponding LangChain integration documentation for the precise requirements.

See the [LangChain init_chat_model documentation](https://python.langchain.com/api_reference/langchain/chat_models/langchain.chat_models.base.init_chat_model.html) for more.

### `[state]`

| Key | Description |
|-----|-------------|
| `guidance` | Default optimizer guidance shown to the Runner. |
| `description` | Public agent description stored in shared state. |
| `user_guidance` | Immutable guidance reflecting the operator’s intent. |
| `accessible_agents` | Comma separated list of agents initially exposed to the Runner. |
| `whitelist` | Agents that must always remain accessible. |
| `blacklist` | Agents that must never be exposed to the Runner. |
| `static_agent_list` | When `true`, the accessible list is locked to the whitelist. |

State values are applied **only when no persisted state exists**. Once
`shared_state.json` is created, the configuration file will no longer overwrite
runtime adjustments, preserving live memory and weight tuning. Update state via
`SharedStateManager` or the Optimizer tools instead. Whitelist/blacklist/static
policy settings remain active regardless of persisted state to honour operator
constraints.

### `[scheduler]`

| Key | Description |
|-----|-------------|
| `heartbeat_interval` | Interval in seconds used for periodic optimizer maintenance. |

### `[oversight]`

| Key | Description |
|-----|-------------|
| `enabled` | Toggle for the oversight LLM (defaults to `false`). |
| `model` | Model identifier using the `provider:model` format accepted by LangChain (e.g. `anthropic:claude-3-sonnet-20240229`). |
| `temperature` | Optional sampling temperature passed to the oversight model. |
| `timeout_ms` | Per-request timeout in milliseconds before falling back to review mode (defaults to 500; increase for production). |
| `enabled_events` | Comma separated list of events to scan (defaults to inbound queries, tool responses, feedback in/out, and final answers). |
| `policy_path` | Optional YAML/JSON file containing allow patterns, auto-block categories, and thresholds. |

Additional keys in `[oversight]` are forwarded directly to `init_chat_model` as keyword arguments, so you can supply provider-specific options (e.g. `max_output_tokens`). When `enabled` is missing, the system starts in log-only mode; set `enabled = true` to begin shadow evaluation, then tighten enforcement via the policy file.

## Example

```
[agent]
name = Research ISOAN
version = 1.1.0
description = Research assistant focused on news synthesis.

[models]
runner = openai:gpt-4o-mini
optimizer = openai:gpt-4o-mini
runner_kwargs = {"temperature": 0.3, "top_p": 0.9}
optimizer_kwargs = {"temperature": 0.1}

[state]
guidance = Prioritise expert sources and summarise concisely.
accessible_agents = News Agent, Knowledge Agent
whitelist = News Agent
blacklist = Weather Agent
static_agent_list = false

[scheduler]
heartbeat_interval = 600
```

Save this as `config/research.cfg` and launch the server with
`TORUSFLOW_CONFIG=config/research.cfg` to apply the settings on first run.

The `*_kwargs` entries let you pass provider-specific options such as
temperature, top-p, or safety settings. Values must be valid JSON objects.

## Reference Configurations

Sample configuration files covering basic, oversight-enabled, and research-oriented
setups live under `docs/config_examples/`. Copy one of these templates into your
deployment repository and adjust the model identifiers, guidance, or oversight policy
to match your environment.
