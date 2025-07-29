# Configuration

The simplified ISOAN implementation no longer reads external configuration
files. All behaviour is baked into the agent: it fans queries to the built-in
fake Torus agents (Weather and News) and records basic conversation history.

The `.cfg` hooks for tweaking model settings or agent metadata were removed during the streamlining effort. Instantiate
`ISOANAgent` directly and, if necessary, call `set_agent_identity` or
`set_accessible_agents` to adjust the defaults programmatically:

```python
from torusflow.isoan_agent import ISOANAgent

agent = ISOANAgent()
agent.set_agent_identity(name="Internal Helper", description="Stub ISOAN")
agent.set_accessible_agents(["Weather Agent"])
```

These setters replace the removed configuration loader and expose the minimal
customisation supported by the legacy agent.
