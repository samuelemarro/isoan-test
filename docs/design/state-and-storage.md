# State & Storage Architecture

ISOAN persists configuration, conversation history, and long-term memory on
disk so the agent can recover across restarts. This document covers the
repositories, file formats, and threading considerations developers should know
about.

## Data Directory Layout

By default, all artefacts live under `~/.torusflow` (overridable via
`TORUSFLOW_DATA_DIR`). The structure looks like:

```
.torusflow/
├── runner_memory.json
├── shared_state.json
└── conversations/
    └── <conversation-id>.json
```

Each file is written atomically using `NamedTemporaryFile` + `os.replace` to
avoid partial writes.

## Shared State (`SharedStateManager`)

- Module: `torusflow/state.py`
- Responsibility: keep the canonical `SharedAgentState` in sync with disk and
  expose thread-safe mutation APIs.
- Key features:
  - `load_state()` returns a deep copy with all fields (weights, guidance,
    whitelist/blacklist).
  - `load_state_for_runner()` strips weights before handing the state to the
    Runner to avoid accidental leakage.
  - `mutate_state(callable)` coordinates modifications under an `RLock` and
    updates `updated_at` timestamps automatically.
  - `refresh_from_network()` rehydrates agent metadata from
    `TorusNetworkClient`, reconciling additions/removals.

`SharedStateRepository` serialises/deserialises `SharedAgentState` via
`JSONFileStore`, which handles file locking (`fcntl` on POSIX) to protect
against concurrent writers.

### Bootstrap Logic

On first run (no `shared_state.json` or empty), `_bootstrap`:

1. Fetches the Torus catalog (`TorusNetworkClient.list_agents()`).
2. Seeds accessible agents (respecting max count and whitelist/blacklist).
3. Populates default guidance/description text.
4. Persists the newly created state before returning.

This ensures the agent always starts with a consistent view, even with an empty
config file.

## Conversation History (`ConversationRepository`)

- Module: `torusflow/storage.py`
- Stores `ConversationRecord` instances per conversation ID.
- Each record captures:
  - `request`: original query metadata.
  - `runner_trace`: array of message dicts from Runner.
  - `optimizer_actions`: serialized tool invocations and adjustments.
  - `feedback`: `FeedbackRecord` list with timestamps and responses.
  - `annotations`: arbitrary dicts (oversight decisions, external notes).
- Provides helpers to search or sample conversations (`find_conversations`,
  `sample_conversations`) for analysis tasks.
- Uses the same atomic write + lock pattern as shared state.

### Oversight Annotations

When oversight is enabled, `OversightManager` appends entries like:

```json
{
  "type": "oversight",
  "event": "answer_out",
  "action": "review",
  "categories": ["keyword_review"],
  "confidence": 0.25,
  "text_hash": "0d7e...",
  "rationale": "Matched REVIEW keyword during answer_out"
}
```

This keeps sensitive content out of the log while preserving enough metadata
for audits.

## Long-term Memory (`LongTermMemory`)

- Module: `torusflow/memory.py`
- Simple append-only JSON store used by the Runner tools to remember facts
  across sessions.
- Each entry includes `timestamp`, `content`, and optional tag list.
- `list_entries(limit)` is used by `retrieve_memory` tool to inject recent
  memories back into the workflow.

## JSON Utilities (`JSONFileStore`)

Shared by both repositories:

- `read(default={})` – returns empty/default dict if file is missing.
- `write(payload)` – persists JSON with indentation for readability.
- Uses dedicated `.lock` files to serialise writers; on POSIX this maps to
  `fcntl.flock`.

## Threading Model

- `SharedStateManager` owns a re-entrant lock to guard read/modify/write cycles.
- `ConversationRepository` does not hold in-memory state; it reads/ writes to
  disk per call. Atomic writes ensure two threads writing the same conversation
  do not corrupt data, but last-write-wins semantics apply.
- Runner/Optimizer typically run in a single-threaded LangGraph execution
  context, but the separation keeps the code safe if the surrounding application
  invokes ISOAN concurrently.

## Failure Modes & Recovery

- **Corrupted JSON** – `JSONFileStore.read` catches `json.JSONDecodeError` and
  returns `{}` to avoid crashing. Callers should detect missing fields and
  re-bootstrap as needed.
- **Missing conversation** – APIs return `None` and the A2A layer translates
  this into a user-visible “conversation missing” message.
- **Filesystem errors** – propagate as `OSError`. Callers should treat persistent
  failures as operator intervention scenarios (e.g. disk full).

## Extending Persistence

When adding new data:

1. Update the relevant dataclass (`SharedAgentState`, `ConversationRecord`,
   etc.) with default values to maintain backward compatibility.
2. Adjust `to_dict`/`from_dict` accordingly.
3. Patch repositories to handle the new fields.
4. Update `docs/configuration.md` or runtime docs if new configuration knobs
   are exposed.

Keep the JSON payloads stable. Avoid reshaping structures unless absolutely
necessary, and document migration steps if a breaking change is unavoidable.
