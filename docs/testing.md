# Testing TorusFlow Locally

With the advanced Runner/Optimizer stack removed, validation is limited to the
lightweight unit tests that exercise the legacy ISOAN behaviour.

## `pytest`

Run the tests to ensure queries and feedback are still recorded correctly:

```
pytest
```

The tests focus on:

- generating a combined answer from the built-in fake Torus agents;
- recording query and feedback history for each conversation.

No auxiliary scripts or background services are required in this trimmed-down
state.
