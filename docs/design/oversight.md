# Oversight Architecture

This note explains how the oversight safety layer is wired into TorusFlow so
maintainers can extend or debug the feature without reverse-engineering the
code base. It complements `design/oversight_old.md` by focusing on the
implementation details that now exist in the repository.

## High-level Flow

1. Configuration determines whether oversight is enabled and which LLM/policy
   settings to use. The agent defaults to disabled, but production deploys are
   expected to opt in.
2. `ISOANAgent` builds a singleton `OversightManager` from the resolved config
   and shares it with the Runner and Optimizer mini-agents.
3. When text crosses trust boundaries (user input, tool output, external
   feedback, final answers) the component hands it to the manager.
4. The manager evaluates policy gates, runs cached decisions, calls the backing
   model if needed, records telemetry, and persists an annotation for audit.
5. Depending on the decision (`allow`, `review`, `block`) the caller continues,
   decorates the message with a review note, or replaces it with a refusal and
   aborts the workflow. The A2A server observes the same metadata and marks the
   task as failed when a block occurs.

## Configuration Path

`torusflow/config.py` extends `AgentConfig` with an `OversightConfig`. Notable
fields:

- `enabled`: opt-in flag (defaults to `false`).
- `model`: `provider:model` identifier passed straight to LangChain
  `init_chat_model`. Legacy `model_provider`/`model_name` pairs are still
  accepted for compatibility.
- `temperature`, `timeout_ms`, `policy_path`, `enabled_events`: runtime tuning.
- `kwargs`: arbitrary key/value pairs forwarded to the chat model factory.

`ISOANAgent` consumes the merged config and invokes
`build_oversight_manager(…)`, passing the shared `ConversationRepository` so
decisions can be attached to persistent records.

## Key Components

### `OversightManager`

- Lives in `torusflow/oversight/manager.py`.
- Handles the enable/disable flag, policy evaluation, caching, telemetry
  emission, and conversation annotations.
- Maintains a simple in-memory cache keyed by `(event_type, text_hash)` to avoid
  repeated scans within a session.
- Emits `oversight.decision` events plus OpenTelemetry span attributes when a
  tracer is active.

### `OversightPolicy`

- Loads optional YAML/JSON rules (`auto_block_categories`, allow-list regex,
  confidence thresholds).
- Determines whether a piece of text should be scanned at all (`enabled_events`,
  bypass flag) and post-processes the model's decision (e.g. upgrade to `block`
  for known-bad categories).

### `OversightService`

- Thin adapter around LangChain; default model is
  `anthropic:claude-3-sonnet-20240229`, timeout 500 ms unless overridden.
- Formats prompts with contextual metadata, invokes the model, and parses the
  JSON response into an `OversightDecision`.
- Ensures malformed responses degrade to `review` instead of silently allowing
  risky payloads.

### `OversightContext` / `OversightDecision`

- Data classes in `torusflow/oversight/schema.py` standardise how event types,
  metadata, and decisions are represented across the stack.

## Integration Points

| Component | Event Types | Behaviour |
|-----------|-------------|-----------|
| `TorusFlowA2AServer` | `inbound_query`, `feedback_in`, `answer_out`, `feedback_out` | Blocks/marks tasks based on decisions and propagates oversight metadata to callers. |
| `ISOANAgent` | `inbound_query`, `answer_out`, `feedback_in`, `feedback_out` | Runs early/late scans and massages replies when a review/block occurs. |
| `RunnerAgent` | `tool_response` | Intercepts tool payloads (particularly remote agent calls) and raises if a block decision is returned. |
| `OptimizerAgent` | `tool_response`, `feedback_out` | Same as Runner but also guards outbound feedback to other agents. |

The manager is attached to both mini-agents during construction so any future
tools can make explicit calls (e.g. storing memories or external API results).

## Persistence & Telemetry

- Conversation annotations store the decision, categories, rationale, confidence
  score, event type, and a hash of the inspected text to avoid persisting raw
  sensitive data.
- Telemetry events include a cached flag so operators can monitor cache hit
  rates and latency distributions.
- Failed model calls or policy bypasses are logged through the standard logging
  channel (`torusflow.oversight.manager/service`).

## Failure & Degradation Modes

- Disabled flag (`enabled=false` or `TORUSFLOW_OVERSIGHT_DISABLED=1`) bypasses
  all checks but still records a single informative log entry at startup.
- Policy bypass (allow pattern, disabled event) returns an allow decision with
  rationale `"Policy bypass."`.
- Model failure or timeout -> decision falls back to `review` with an explicit
  failure rationale, ensuring a human-visible cue.
- Cache entries are in-memory only; restarting the process clears them, which is
  acceptable because the cost of re-scanning is low relative to safety.

## Extending the System

- **New event types:** add a constant to `DEFAULT_ENABLED_EVENTS`, thread the
  event through the relevant call-site, and update policy docs/tests.
- **Additional allow/block heuristics:** enhance `OversightPolicy.apply`.
- **Alternate storage:** swap in a repository implementation compatible with the
  `ConversationRepository` interface and pass it to `ISOANAgent`.
- **Batching / streaming:** `OversightService` currently uses a simple JSON
  schema; adapt `_build_messages` and `_parse_response` for more complex prompts
  if the provider requires it.

## Local Testing

- `scripts/test_oversight.py` provides a self-contained smoke test that stubs
  LangChain, LangGraph, network calls, and the oversight model so developers can
  validate control flow without external dependencies.
- `python -m compileall torusflow` remains a quick static sanity check after
  refactors.

## Documentation Checklist

When updating the feature, ensure:

1. `docs/oversight.md` remains accurate for operators (enablement steps and
   policy hints).
2. `docs/configuration.md` correctly enumerates config keys.
3. This document reflects any new integration points or failure behaviours.
