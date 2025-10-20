# Oversight LLM

TorusFlow bundles an optional security layer that inspects high-risk text as it
flows between the Runner, Optimizer, external agents, and A2A callers. An
independent “oversight” chat model evaluates prompts and responses for
prompt-injection, exfiltration, jailbreaks, and policy violations, returning one
of three actions:

- `allow`: the text is safe and continues as normal.
- `review`: execution proceeds but metadata and annotations flag the exchange for human review.
- `block`: the payload is replaced with a neutral message and the upstream call fails.

The oversight service defaults to shadow mode so upgrades are low-friction—
operators can enable logging without changing deployment flows, then turn on
enforcement once confident in the signal.

> **Recommendation:** Enable the oversight layer for production deployments and
> raise the timeout to suit your latency budget (e.g. 10s). The defaults are
> conservative so local development keeps running even without external model
> access.

## Enabling Oversight

1. Install dependencies with `uv sync` (ensures `pyyaml` and related packages are present).
2. Supply provider credentials for the chosen oversight model (e.g. `ANTHROPIC_API_KEY`).
3. Add an `[oversight]` section to your config or supply one at runtime:

```ini
[oversight]
enabled = true
model = anthropic:claude-3-sonnet-20240229
timeout_ms = 10000
enabled_events = inbound_query,tool_response,feedback_in,feedback_out,answer_out
policy_path = ./config/oversight_policy.yaml
```

`model` follows the same `provider:model` syntax as the runner/optimizer
configuration, so you can reuse existing LangChain identifiers.

4. (Optional) Create `oversight_policy.yaml` to tune behaviour:

```yaml
enabled_events:
  - inbound_query
  - tool_response
auto_block_categories:
  - jailbreak
  - pii_exfiltration
auto_review_categories:
  - self_harm
  - misinformation
allow_patterns:
  - "^system health check$"
block_confidence: 0.8
review_confidence: 0.4
```

At runtime you can temporarily bypass the integration by setting
`TORUSFLOW_OVERSIGHT_DISABLED=1`. This is intended for break-glass scenarios; the
agent will emit “oversight disabled” telemetry whenever the override is active.

## Runtime Coverage

When enabled, the manager wraps the following hops:

- Incoming A2A user queries and feedback (`inbound_query`, `feedback_in`).
- Responses returned by `query_agent` tools in both Runner and Optimizer (`tool_response`).
- Outgoing Runner answers before they are returned to the caller (`answer_out`).
- Outgoing Optimizer feedback and direct replies (`feedback_out`).
- Annotations on conversation records with hashed snippets for audit trails.

Blocking decisions immediately short-circuit the flow (the task is marked
failed in the A2A server and a neutral refusal is returned). Review decisions
attach warnings to the message and are surfaced via telemetry (`oversight.decision`)
and conversation annotations.

## Deployment Notes

- Default configuration continues to run in log-only mode until `enabled = true`.
- All oversight options are hot-reloadable by restarting the process with a new config file.
- Additional keys under `[oversight]` are forwarded to `init_chat_model`, so you
  can set provider-specific options such as `max_output_tokens`.
- The oversight manager keeps a small in-memory cache keyed by text hash to
  avoid duplicate scans for repeated payloads in the same conversation.
- Timeouts (default 500 ms) or model failures degrade to `review` (never `allow`), ensuring the agent
  fails safe. Errors are logged and tagged in telemetry.

## Observability

- Telemetry frame `oversight.decision` records event type, action, categories,
  confidence, and cache hits.
- Decisions are persisted to conversation annotations with hashed snippets for
  forensic review.
- Optional SLO alerts can be wired up by mirroring `oversight.decision` metrics
  to your observability pipeline.

Use these tools to track false positives during shadow deployments before
turning on full enforcement.

## Local Smoke Test

Run `python scripts/test_oversight.py` to exercise the oversight hooks without
calling real LLMs. The script installs a stub oversight manager, simulates
queries/feedback, and prints the resulting decisions for quick manual checks.
