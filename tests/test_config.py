from pathlib import Path

from torusflow.config import (
    AgentConfig,
    load_agent_config,
    load_agent_config_from_mapping,
    merge_agent_configs,
    OversightConfig,
)


def test_load_agent_config_supports_provider_name(tmp_path):
    config_path = tmp_path / "config.ini"
    config_path.write_text(
        """
[agent]
name = Test Agent

[oversight]
enabled = true
model_provider = anthropic
model_name = claude-3-sonnet-20240229
temperature = 0.2
timeout_ms = 750
enabled_events = inbound_query,answer_out
""",
        encoding="utf-8",
    )

    cfg = load_agent_config(config_path)
    assert cfg.agent_name == "Test Agent"
    assert cfg.oversight.enabled is True
    assert cfg.oversight.model == "anthropic:claude-3-sonnet-20240229"
    assert cfg.oversight.temperature == 0.2
    assert cfg.oversight.timeout_ms == 750
    assert cfg.oversight.enabled_events == ["inbound_query", "answer_out"]


def test_load_agent_config_from_mapping_prefers_model_key():
    data = {
        "oversight": {
            "enabled": True,
            "model": "anthropic:claude-3-haiku",
            "temperature": 0.1,
        }
    }
    cfg = load_agent_config_from_mapping(data)
    assert cfg.oversight.enabled is True
    assert cfg.oversight.model == "anthropic:claude-3-haiku"
    assert cfg.oversight.temperature == 0.1


def test_merge_agent_configs_overrides_model_and_events():
    base = AgentConfig(
        oversight=OversightConfig(
            enabled=False,
            model="anthropic:claude-3-opus",
            enabled_events=["inbound_query"],
            kwargs={"foo": "bar"},
        ),
        oversight_defined=True,
    )
    override = AgentConfig(
        oversight=OversightConfig(
            enabled=True,
            model="openai:gpt-4o-mini",
            enabled_events=["answer_out"],
            kwargs={"foo": "override", "baz": "qux"},
        ),
        oversight_defined=True,
    )

    merged = merge_agent_configs(base, override)
    assert merged.oversight.enabled is True
    assert merged.oversight.model == "openai:gpt-4o-mini"
    # override enabled_events should replace base when provided
    assert merged.oversight.enabled_events == ["answer_out"]
    # kwargs merged with override taking precedence
    assert merged.oversight.kwargs == {"foo": "override", "baz": "qux"}
