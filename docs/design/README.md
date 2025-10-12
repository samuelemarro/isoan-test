# TorusFlow Design Notes

These documents capture the architecture that underpins the TorusFlow ISOAN
agent. They are aimed at developers who want to understand how the system fits
together before diving into the source.

## Document Map

- [`isoan.md`](isoan.md) – Core runtime architecture: Runner/Optimizer
  collaboration, shared state, A2A integration, and control flow.
- [`oversight.md`](oversight.md) – Security oversight pipeline powered by a
  secondary LLM and configurable policy engine.
- [`state-and-storage.md`](state-and-storage.md) – Persistence layer, memory
  utilities, and how shared configuration lives on disk.

Additional operational topics (configuration, testing, telemetry) remain in the
top-level `docs/` directory.

## Guiding Principles

- **Separation of concerns:** Runner focuses on fulfilling requests, Optimizer
  on governance, Oversight on safety. Each module owns a distinct surface area.
- **Config-driven behaviour:** Most runtime changes (models, policies, heartbeat
  cadence) derive from `AgentConfig` or environment overrides.
- **Observability first:** Every major interaction emits structured telemetry so
  issues can be diagnosed post hoc.
- **Fail-safe:** When dependencies misbehave (LLM errors, config issues),
  components attempt to degrade gracefully rather than corrupting state.

## Reading Order

1. Start with `isoan.md` to understand the main execution loops.
2. Skim `state-and-storage.md` to see where data is written and how it is
   reloaded across runs.
3. Review `oversight.md` if you plan to work on the safety layer or need to add
   new scan points.

Expect these documents to evolve; contributions that clarify tricky edges or add
sequence diagrams are welcome. When behaviour changes materially, update both
the code comments and the relevant design note.
