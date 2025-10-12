# ISOAN Runtime Architecture

This note dives into the core execution model: how the Runner and Optimizer
mini-agents collaborate, how shared state is managed, and how external systems
interact with TorusFlow.

## Top-level Components

```
┌────────────────┐      ┌──────────────────┐
│ A2A Interface  │────▶│   ISOANAgent     │
└────────────────┘      └────────┬─────────┘
                                 │
                 ┌───────────────┴────────────────┐
                 │                                │
          ┌──────▼──────┐                   ┌──────▼───────┐
          │ RunnerAgent │                   │OptimizerAgent│
          └──────┬──────┘                   └──────┬───────┘
                 │                                 │
         ┌───────▼──────────┐              ┌───────▼────────┐
         │SharedStateManager│              │ConversationRepo│
         └──────────────────┘              └────────────────┘
```

- **`TorusFlowA2AServer`** exposes ISOAN over the python-a2a protocol,
  converting tasks into ISOAN `query`/`feedback` calls while propagating
  telemetry headers.
- **`ISOANAgent`** orchestrates the Runner/Optimizer pair, mediates access to
  shared state, and surfaces consistent metadata about the agent.
- **`RunnerAgent`** fulfils user requests by invoking LLM tools via LangGraph,
  calling out to other Torus agents when necessary.
- **`OptimizerAgent`** observes Runner traces and external feedback to adjust
  configuration, accessible agents, and long-term guidance.
- **`SharedStateManager`** persists and synchronises `SharedAgentState`
  (accessible agents, guidance, policies).
- **`ConversationRepository`** stores per-conversation traces, annotations, and
  feedback to support audit and replay.

## Configuration Resolution

`ISOANAgent.__init__` composes configuration from three sources:

1. Default `AgentConfig()` instance.
2. Optional file pointed to by `config_path` or `TORUSFLOW_CONFIG`.
3. Runtime overrides supplied as mappings or `AgentConfig` instances.

`merge_agent_configs` applies overrides field-by-field, allowing partial updates
without clobbering unspecified defaults. Model identifiers follow the
`provider:model` format consumed by LangChain (`openai:gpt-4o-mini`, etc.).

After merging:

- The agent metadata (`_agent_name`, `description`, `version`) is updated.
- Runner/Optimizer model kwargs are extracted via `_extract_model_settings`.
- `SharedStateManager.has_persisted_state()` determines whether the initial state
  should be seeded from config or left untouched so persisted data wins.

## Query Flow

1. A2A task arrives → `ISOANAgent.query(user_query, conversation_id?, metadata?)`.
2. Conversation ID is assigned (existing or UUID4).
3. Runner span starts (`runner.query`); `SharedStateManager` loads a sanitized
   view for the Runner (weights stripped).
4. Runner builds an instruction prompt containing accessible agent listing and
   current guidance.
5. LangGraph executes the ReAct loop using `get_runner_model` and structured
   tools:
   - `query_agent`: call another Torus agent via `TorusNetworkClient`.
   - `store_memory` / `retrieve_memory`: interact with `LongTermMemory`.
   - `provide_answer`: mark final output.
6. Trace is formatted and appended to the conversation record; telemetry events
   capture each step.
7. Optimizer span starts (`optimizer.observe_runner_trace`):
   - Loads full shared state (with weights).
   - Formats Runner trace into the Optimizer prompt.
   - Executes LangGraph tools to tweak configuration.
   - Appends optimizer actions to the conversation record.
8. `ISOANAgent` returns a `QueryResponse` containing:
   - Answer text.
   - Runner/Optimizer structured traces.
   - Raw LangChain payloads for debugging.
   - Conversation ID for subsequent feedback rounds.

If oversight is enabled, inbound/outbound text is scanned before the Runner
executes and before returning the final answer (see `oversight.md`).

## Feedback Flow

1. External feedback arrives via A2A → `ISOANAgent.feedback(conversation_id, sender, message)`.
2. Feedback is appended to the conversation record.
3. Optimizer constructs a specialised prompt (feedback context + configuration
   snapshot) and runs through its toolset:
   - May adjust guidance or accessible agents in response.
   - Can dispatch further feedback via `send_feedback`.
   - Returns a textual acknowledgement via `respond_to_feedback`.
4. Conversation record is updated with the optimizer actions and reply.
5. `FeedbackResponse` is returned (subject to oversight scanning if enabled).

## Heartbeat & Maintenance

- `ISOANAgent.heartbeat()` triggers `OptimizerAgent.periodic_check()` every
  `heartbeat_interval` seconds (configurable). This prompts the Optimizer to
  refresh the Torus agent directory and recalibrate weights without waiting for
  user traffic.
- `SharedStateManager.refresh_from_network()` re-synchronises agent metadata and
  weights with `TorusNetworkClient`.

## Telemetry Hooks

- `torusflow.telemetry` configures OpenTelemetry providers once and exposes
  helper APIs.
- Each public method (`runner.query`, `optimizer.observe_runner_trace`, etc.)
  wraps execution in spans and emits structured events via `record_event`.
- Network interactions include trace headers (`inject_trace_headers`) so
  downstream agents can correlate activity.

## Error Handling

- LangGraph recursion limits bubble up as `GraphRecursionError`. When caught the
  span records the exception and an event (`runner.recursion_limit`,
  `optimizer.recursion_limit`) is emitted.
- Runner tools raise on oversight blocks or backend failures. These propagate to
  the A2A layer where the task is marked failed.
- Shared-state mutations occur under locks (`threading.RLock`) to ensure
  consistent persistence when multiple threads mutate state in-process.

## Extensibility Guidelines

- **Adding tools:** pass `extra_tools` iterables when constructing Runner or
  Optimizer, or modify their tool lists directly. Follow the existing pattern of
  wrapping logic in span contexts and recording events.
- **New agent metadata:** extend `AgentMetadata`/`AgentConfig` and ensure
  `merge_agent_configs` preserves backward compatibility.
- **Alternate surfaces:** reuse `ISOANAgent` directly (e.g. CLI) by bypassing
  the A2A server; the orchestration logic requires only a `conversation_id` and
  optional metadata.

Consult `docs/oversight.md` for safety-layer specifics and
`docs/design/state-and-storage.md` for persistence details.
