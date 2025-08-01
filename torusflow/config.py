"""Configuration loader for TorusFlow agents."""

from __future__ import annotations

import configparser
from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import List, Mapping, Optional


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
    blacklist: List[str] = field(default_factory=list)
    static_agent_list: bool = False
    heartbeat_interval: Optional[float] = None
    whitelist_defined: bool = False
    blacklist_defined: bool = False
    static_agent_list_defined: bool = False
    heartbeat_interval_defined: bool = False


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
    )


def load_agent_config_from_mapping(data: Mapping[str, object]) -> AgentConfig:
    agent_section = data.get("agent") if isinstance(data.get("agent"), Mapping) else {}
    model_section = data.get("models") if isinstance(data.get("models"), Mapping) else {}
    state_section = data.get("state") if isinstance(data.get("state"), Mapping) else {}
    scheduler_section = data.get("scheduler") if isinstance(data.get("scheduler"), Mapping) else {}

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
    )
    return result
