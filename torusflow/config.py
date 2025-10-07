"""Configuration loader for TorusFlow agents."""

from __future__ import annotations

import configparser
from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional


@dataclass
class OversightConfig:
    enabled: bool = False
    model: Optional[str] = None
    temperature: Optional[float] = None
    timeout_ms: Optional[int] = None
    policy_path: Optional[str] = None
    enabled_events: List[str] = field(default_factory=list)
    kwargs: Dict[str, object] = field(default_factory=dict)


@dataclass
class AgentConfig:
    accessible_agents: List[str] = field(default_factory=list)
    guidance: Optional[str] = None
    description: Optional[str] = None
    user_guidance: Optional[str] = None
    agent_name: Optional[str] = None
    agent_description: Optional[str] = None
    agent_version: Optional[str] = None
    runner_model: Optional[str] = None
    optimizer_model: Optional[str] = None
    runner_kwargs: Optional[Mapping[str, object]] = None
    optimizer_kwargs: Optional[Mapping[str, object]] = None
    whitelist: List[str] = field(default_factory=list)
    whitelist_defined: bool = False
    blacklist: List[str] = field(default_factory=list)
    blacklist_defined: bool = False
    static_agent_list: bool = False
    heartbeat_interval: Optional[float] = None
    static_agent_list_defined: bool = False
    heartbeat_interval_defined: bool = False
    oversight: OversightConfig = field(default_factory=OversightConfig)
    oversight_defined: bool = False


def _split(value: Optional[str]) -> List[str]:
    if not value:
        return []
    return [item.strip() for item in value.split(",") if item.strip()]


def _parse_mapping(value: Optional[str]) -> Optional[Mapping[str, object]]:
    if not value:
        return None

    if isinstance(value, Mapping):
        return value  # Already a mapping, return as is
    try:
        data = json.loads(value)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON mapping: {value}") from exc
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object for *_kwargs entries")
    return data


def load_agent_config(path: str | Path) -> AgentConfig:
    parser = configparser.ConfigParser()
    with Path(path).expanduser().open("r", encoding="utf-8") as stream:
        parser.read_file(stream)

    state_section = parser["state"] if parser.has_section("state") else {}
    accessible_agents = _split(state_section.get("accessible_agents"))
    guidance = state_section.get("guidance")
    description = state_section.get("description")
    user_guidance = state_section.get("user_guidance")
    whitelist_key = "whitelist" in state_section
    blacklist_key = "blacklist" in state_section
    static_key = "static_agent_list" in state_section
    whitelist = _split(state_section.get("whitelist"))
    blacklist = _split(state_section.get("blacklist"))
    static_agent_list = (
        state_section.get("static_agent_list", "false").strip().lower() in {"1", "true", "yes"}
    )

    agent_section = parser["agent"] if parser.has_section("agent") else {}
    agent_name = agent_section.get("name")
    agent_description = agent_section.get("description")
    agent_version = agent_section.get("version")

    model_section = parser["models"] if parser.has_section("models") else {}
    runner_model = model_section.get("runner")
    optimizer_model = model_section.get("optimizer")
    runner_kwargs = _parse_mapping(model_section.get("runner_kwargs"))
    optimizer_kwargs = _parse_mapping(model_section.get("optimizer_kwargs"))

    scheduler_section = parser["scheduler"] if parser.has_section("scheduler") else {}
    heartbeat_interval = scheduler_section.get("heartbeat_interval")
    heartbeat_value = float(heartbeat_interval) if heartbeat_interval else None
    heartbeat_defined = "heartbeat_interval" in scheduler_section

    oversight = OversightConfig()
    oversight_defined = parser.has_section("oversight")
    if parser.has_section("oversight"):
        oversight_section = parser["oversight"]
        oversight.enabled = oversight_section.get("enabled", "false").strip().lower() in {"1", "true", "yes"}
        model_entry = oversight_section.get("model")
        if model_entry:
            oversight.model = model_entry.strip()
        else:
            provider = oversight_section.get("model_provider")
            name = oversight_section.get("model_name")
            if provider and name:
                oversight.model = name if ":" in name else f"{provider}:{name}"
        if oversight_section.get("temperature") is not None:
            try:
                oversight.temperature = float(oversight_section.get("temperature"))
            except ValueError:
                raise ValueError("oversight.temperature must be numeric")
        if oversight_section.get("timeout_ms") is not None:
            try:
                oversight.timeout_ms = int(oversight_section.get("timeout_ms"))
            except ValueError:
                raise ValueError("oversight.timeout_ms must be an integer")
        oversight.policy_path = oversight_section.get("policy_path") or oversight.policy_path
        if oversight_section.get("enabled_events"):
            oversight.enabled_events = _split(oversight_section.get("enabled_events"))
        for key, raw in oversight_section.items():
            if key in {
                "enabled",
                "model",
                "temperature",
                "timeout_ms",
                "policy_path",
                "enabled_events",
                "model_provider",
                "model_name",
            }:
                continue
            oversight.kwargs[key] = raw

    return AgentConfig(
        accessible_agents=accessible_agents,
        guidance=guidance,
        description=description,
        user_guidance=user_guidance,
        agent_name=agent_name,
        agent_description=agent_description,
        agent_version=agent_version,
        runner_model=runner_model,
        optimizer_model=optimizer_model,
        runner_kwargs=runner_kwargs,
        optimizer_kwargs=optimizer_kwargs,
        whitelist=whitelist,
        blacklist=blacklist,
        static_agent_list=static_agent_list,
        heartbeat_interval=heartbeat_value,
        whitelist_defined=whitelist_key,
        blacklist_defined=blacklist_key,
        static_agent_list_defined=static_key,
        heartbeat_interval_defined=heartbeat_defined,
        oversight=oversight,
        oversight_defined=oversight_defined,
    )


def load_agent_config_from_mapping(data: Mapping[str, object]) -> AgentConfig:
    agent_section = data.get("agent") if isinstance(data.get("agent"), Mapping) else {}
    model_section = data.get("models") if isinstance(data.get("models"), Mapping) else {}
    state_section = data.get("state") if isinstance(data.get("state"), Mapping) else {}
    scheduler_section = data.get("scheduler") if isinstance(data.get("scheduler"), Mapping) else {}
    oversight_section = data.get("oversight") if isinstance(data.get("oversight"), Mapping) else {}

    cfg = AgentConfig()

    cfg.agent_name = agent_section.get("name") if isinstance(agent_section, Mapping) else None
    cfg.agent_description = agent_section.get("description") if isinstance(agent_section, Mapping) else None
    cfg.agent_version = agent_section.get("version") if isinstance(agent_section, Mapping) else None

    if isinstance(model_section, Mapping):
        cfg.runner_model = model_section.get("runner")
        cfg.optimizer_model = model_section.get("optimizer")
        if "runner_kwargs" in model_section:
            cfg.runner_kwargs = _parse_mapping(model_section.get("runner_kwargs"))
        if "optimizer_kwargs" in model_section:
            cfg.optimizer_kwargs = _parse_mapping(model_section.get("optimizer_kwargs"))

    if isinstance(state_section, Mapping):
        cfg.guidance = state_section.get("guidance")
        cfg.description = state_section.get("description")
        cfg.user_guidance = state_section.get("user_guidance")
        cfg.accessible_agents = _split(state_section.get("accessible_agents"))
        cfg.whitelist = _split(state_section.get("whitelist"))
        cfg.blacklist = _split(state_section.get("blacklist"))
        if "whitelist" in state_section:
            cfg.whitelist_defined = True
        if "blacklist" in state_section:
            cfg.blacklist_defined = True
        if "static_agent_list" in state_section:
            value = str(state_section.get("static_agent_list")).strip().lower()
            cfg.static_agent_list = value in {"1", "true", "yes"}
            cfg.static_agent_list_defined = True

    if isinstance(scheduler_section, Mapping) and "heartbeat_interval" in scheduler_section:
        try:
            cfg.heartbeat_interval = float(scheduler_section.get("heartbeat_interval"))
            cfg.heartbeat_interval_defined = True
        except (TypeError, ValueError):
            pass

    if isinstance(oversight_section, Mapping):
        cfg.oversight_defined = True
        cfg.oversight.enabled = bool(oversight_section.get("enabled", cfg.oversight.enabled))
        if "model" in oversight_section and oversight_section.get("model"):
            cfg.oversight.model = str(oversight_section.get("model"))
        else:
            provider = oversight_section.get("model_provider")
            name = oversight_section.get("model_name")
            if provider and name:
                cfg.oversight.model = str(name) if ":" in str(name) else f"{provider}:{name}"
        if "temperature" in oversight_section:
            try:
                cfg.oversight.temperature = float(oversight_section.get("temperature"))
            except (TypeError, ValueError):
                raise ValueError("oversight.temperature must be numeric")
        if "timeout_ms" in oversight_section:
            try:
                cfg.oversight.timeout_ms = int(oversight_section.get("timeout_ms"))
            except (TypeError, ValueError):
                raise ValueError("oversight.timeout_ms must be an integer")
        if "policy_path" in oversight_section:
            cfg.oversight.policy_path = str(oversight_section.get("policy_path"))
        if "enabled_events" in oversight_section:
            events = oversight_section.get("enabled_events")
            if isinstance(events, str):
                cfg.oversight.enabled_events = _split(events)
            elif isinstance(events, Iterable):
                cfg.oversight.enabled_events = [str(item) for item in events]
        extra_kwargs = {
            key: value
            for key, value in oversight_section.items()
            if key
            not in {
                "enabled",
                "model",
                "temperature",
                "timeout_ms",
                "policy_path",
                "enabled_events",
                "model_provider",
                "model_name",
            }
        }
        cfg.oversight.kwargs.update(extra_kwargs)

    return cfg


def merge_agent_configs(base: AgentConfig, override: AgentConfig) -> AgentConfig:
    result = AgentConfig(
        accessible_agents=override.accessible_agents or base.accessible_agents,
        guidance=override.guidance if override.guidance is not None else base.guidance,
        description=override.description if override.description is not None else base.description,
        user_guidance=override.user_guidance if override.user_guidance is not None else base.user_guidance,
        agent_name=override.agent_name or base.agent_name,
        agent_description=override.agent_description or base.agent_description,
        agent_version=override.agent_version or base.agent_version,
        runner_model=override.runner_model or base.runner_model,
        optimizer_model=override.optimizer_model or base.optimizer_model,
        runner_kwargs=override.runner_kwargs if override.runner_kwargs is not None else base.runner_kwargs,
        optimizer_kwargs=override.optimizer_kwargs if override.optimizer_kwargs is not None else base.optimizer_kwargs,
        whitelist=override.whitelist or base.whitelist,
        blacklist=override.blacklist or base.blacklist,
        static_agent_list=override.static_agent_list if override.static_agent_list_defined else base.static_agent_list,
        heartbeat_interval=override.heartbeat_interval if override.heartbeat_interval_defined else base.heartbeat_interval,
        whitelist_defined=override.whitelist_defined or base.whitelist_defined,
        blacklist_defined=override.blacklist_defined or base.blacklist_defined,
        static_agent_list_defined=override.static_agent_list_defined or base.static_agent_list_defined,
        heartbeat_interval_defined=override.heartbeat_interval_defined or base.heartbeat_interval_defined,
        oversight=_merge_oversight(base.oversight, override.oversight, override.oversight_defined),
        oversight_defined=override.oversight_defined or base.oversight_defined,
    )
    return result


def _merge_oversight(
    base: OversightConfig,
    override: OversightConfig,
    override_defined: bool,
) -> OversightConfig:
    if not override_defined:
        return OversightConfig(
            enabled=base.enabled,
            model=base.model,
            temperature=base.temperature,
            timeout_ms=base.timeout_ms,
            policy_path=base.policy_path,
            enabled_events=list(base.enabled_events),
            kwargs=dict(base.kwargs),
        )

    merged = OversightConfig(
        enabled=override.enabled,
        model=override.model or base.model,
        temperature=override.temperature if override.temperature is not None else base.temperature,
        timeout_ms=override.timeout_ms if override.timeout_ms is not None else base.timeout_ms,
        policy_path=override.policy_path or base.policy_path,
        enabled_events=list(override.enabled_events) or list(base.enabled_events),
        kwargs=dict(base.kwargs),
    )
    merged.kwargs.update(override.kwargs)
    return merged
