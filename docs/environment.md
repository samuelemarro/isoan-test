# Environment Variables

The TorusFlow runtime honours a small set of environment variables:

| Variable | Description |
|----------|-------------|
| `TORUSFLOW_PORT` | HTTP port used by `main.py` when launching the A2A server. |
| `TORUSFLOW_AGENT_URL` | Public URL advertised in the A2A agent card. Defaults to `http://localhost:{port}`. |
| `TORUSFLOW_CONFIG` | Optional path to an INI-style configuration file consumed by `ISOANAgent`. |
| `TORUSFLOW_DATA_DIR` | Directory used to persist shared state and conversation logs. Defaults to `./.torusflow`. |
| `OPENAI_API_KEY` | API key required when using the OpenAI Chat model fallback in `torusflow.llm`. |

All language-model specific settings (model name, temperature, factories) should
be supplied via the configuration file rather than environment variables.

> Note: Depending on the provider specified in your model string, additional
> environment variables might be required (e.g. `ANTHROPIC_API_KEY`, `MISTRAL_API_KEY`).
> Refer to the matching LangChain integration documentation for the complete list.
