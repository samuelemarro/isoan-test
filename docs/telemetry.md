# TorusFlow Telemetry Guide

TorusFlow instruments the Runner, Optimizer, and Torus network integration with OpenTelemetry spans and events. This document describes the telemetry surface so you can inspect behaviour locally or ship data to a backend.

## Spans

Spans capture the lifecycle of high level operations.

| Span name | Description | Key attributes |
|-----------|-------------|----------------|
| `isoan.query` | End-to-end handling of a `query` request. | `conversation_id` |
| `isoan.feedback` | Processing of external feedback. | `conversation_id`, `sender` |
| `isoan.heartbeat` | Periodic optimizer maintenance. | *None* |
| `runner.query` | Runner execution for a single conversation. | `conversation_id`, `runner.accessible_agents`, `runner.guidance.size` |
| `runner.tool.query_agent` | External agent invocation via Torus network. | `agent`, `response.length` |
| `optimizer.observe_trace` | Optimizer review of the latest Runner trace. | `conversation_id` |
| `optimizer.handle_feedback` | Optimizer reaction to explicit feedback. | `conversation_id`, `sender` |
| `torus.*` | Calls into the Torus network bindings (e.g., `torus.invoke_agent`). | Operation specific (e.g., `agent`, `weight`) |

## Events

Events are emitted inside spans to retain structured context without creating additional spans.

### Runner events

| Event name | Description | Key attributes |
|------------|-------------|----------------|
| `runner.answer` | Final answer delivered by the Runner. | `conversation_id`, `answer`, `answer.size` |
| `runner.trace.message` | Every message produced or consumed while the Runner agent reasons. Includes the internal “thinking” steps from the LLM. | `conversation_id`, `sequence`, `role`, `content`, `content.size`, optional `tool_calls`, optional `name`, optional `llm.phase` |
| `runner.store_memory` | Long term memory writes. | `timestamp`, `tags` |

`llm.phase` communicates how a Runner assistant message should be interpreted:

- `thought`: internal reasoning with no tool call.
- `action`: reasoning that triggers tool usage.
- `final`: message that invokes the `provide_answer` tool.

### Optimizer events

| Event name | Description | Key attributes |
|------------|-------------|----------------|
| `optimizer.trace.message` | Messages generated while the Optimizer evaluates traces or feedback. | `conversation_id`, `stage`, `sequence`, `role`, `content`, `content.size`, optional `tool_calls`, optional `name`, optional `llm.phase` |

`stage` denotes the entrypoint (`observe_trace` or `feedback`). The `llm.phase` attribute mirrors the Runner semantics, with `final` indicating a response via `respond_to_feedback`.

### A2A server events

| Event name | Description | Key attributes |
|------------|-------------|----------------|
| `a2a.task.received` | Incoming task metadata from the python-a2a server. | `task_id`, `task_type` |
| `a2a.query.completed` | Query completion metadata propagated back to the caller. | `task_id`, `conversation_id`, `answer_size` |
| `a2a.feedback.completed` | Feedback completion notification. | `task_id`, `conversation_id` |
| `root.probe` | Result of a scheduled root probe query. | `probe_id`, `conversation_id`, `answer_size` |
| `root.heartbeat` | Periodic heartbeat invoked by the root probe server. | `optimizer_trace_size` |

### Trace propagation across A2A boundaries

Inbound A2A tasks may include a `telemetry` dictionary (or raw `traceparent`/`tracestate` keys) in their metadata. TorusFlow extracts this W3C Trace Context and starts server-side spans as children of the supplied parent span. When TorusFlow invokes another agent via the Torus network it injects the active trace context into the outbound payload, allowing downstream agents to continue the trace if they follow the same convention. For custom integrations, call `inject_trace_headers()` to obtain the headers to send, and `extract_trace_context()` when accepting external tasks to restore the context before starting new spans.

## Message payloads

Message bodies (`content`) are captured as plain strings. Ensure your telemetry backend redacts sensitive information if required.

## Configuration

To direct TorusFlow to a specific telemetry backend, configure OpenTelemetry via environment variables before launching the server. TorusFlow programs the global tracer and meter providers on startup, so any exporters referenced by the standard `OTEL_` environment variables will be picked up automatically.

### Disabling telemetry for tests

In unit/integration tests you can disable instrumentation by calling `torusflow.telemetry.disable_telemetry(reason="pytest")`. The helper flips a global flag so `get_tracer` and `get_meter` return lightweight no-ops that satisfy the Span API (they support `set_attribute`, `record_exception`, etc.) without emitting data. The function also logs a warning noting telemetry is disabled; avoid using it in production paths.
