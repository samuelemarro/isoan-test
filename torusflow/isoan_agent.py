"""High-level ISOAN agent composed of Runner and Optimizer."""

from __future__ import annotations

import os
import uuid
from contextlib import nullcontext
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Mapping, Optional

from langchain.tools import Tool

from torusflow.config import (
    AgentConfig,
    load_agent_config,
    load_agent_config_from_mapping,
    merge_agent_configs,
)
from torusflow.oversight import OversightManager, build_oversight_manager
from torusflow.optimizer import OptimizerAgent, OptimizerOutcome
from torusflow.runner import RunnerAgent, RunnerResult
from torusflow.state import SharedStateManager
from torusflow.storage import ConversationRepository
from torusflow.telemetry import configure_telemetry, get_tracer


@dataclass
class QueryResponse:
    conversation_id: str
    answer: str
    runner_trace: List[Dict[str, Any]]
    optimizer_trace: List[Dict[str, Any]]
    raw_runner: Dict[str, Any]
    raw_optimizer: Dict[str, Any]
    oversight: Optional[Dict[str, Any]] = None


@dataclass
class FeedbackResponse:
    conversation_id: str
    reply: str
    oversight: Optional[Dict[str, Any]] = None


DEFAULT_AGENT_NAME = "TorusFlow ISOAN Agent"
DEFAULT_AGENT_DESCRIPTION = "Canonical TorusFlow agent exposing query and feedback endpoints."
DEFAULT_AGENT_VERSION = "0.2.0"
DEFAULT_HEARTBEAT_INTERVAL = 600


class ISOANAgent:
    """Coordinates Runner and Optimizer interactions."""

    def __init__(
        self,
        *,
        state_manager: Optional[SharedStateManager] = None,
        conversation_repository: Optional[ConversationRepository] = None,
        config_path: Optional[str] = None,
        config: Optional[object] = None,
        config_overrides: Optional[object] = None,
        runner_extra_tools: Optional[Iterable[Tool]] = None,
        optimizer_extra_tools: Optional[Iterable[Tool]] = None,
    ) -> None:
        configure_telemetry()
        self._tracer = get_tracer("torusflow.isoan")
        self._state_manager = state_manager or SharedStateManager()
        self._conversation_repo = conversation_repository or ConversationRepository()

        self._agent_name = DEFAULT_AGENT_NAME
        self._agent_description = DEFAULT_AGENT_DESCRIPTION
        self._agent_version = DEFAULT_AGENT_VERSION
        self._heartbeat_interval = DEFAULT_HEARTBEAT_INTERVAL
        self._oversight: Optional[OversightManager] = None

        resolved_config = config_path or os.getenv("TORUSFLOW_CONFIG")

        # Start from an empty config so we can merge file-based, default, and runtime overrides.
        merged = AgentConfig()

        if resolved_config:
            merged = merge_agent_configs(merged, load_agent_config(resolved_config))

        if config is not None:
            if isinstance(config, AgentConfig):
                merged = merge_agent_configs(merged, config)
            elif isinstance(config, Mapping):
                merged = merge_agent_configs(merged, load_agent_config_from_mapping(config))
            else:
                raise TypeError("config must be an AgentConfig or mapping")

        if config_overrides is not None:
            if isinstance(config_overrides, AgentConfig):
                merged = merge_agent_configs(merged, config_overrides)
            elif isinstance(config_overrides, Mapping):
                merged = merge_agent_configs(merged, load_agent_config_from_mapping(config_overrides))
            else:
                raise TypeError("config_overrides must be an AgentConfig or mapping")

        self._apply_agent_config(
            merged,
            allow_state_updates=not self._state_manager.has_persisted_state(),
        )

        if merged.heartbeat_interval_defined and merged.heartbeat_interval is not None:
            self._heartbeat_interval = merged.heartbeat_interval

        runner_model_settings = self._extract_model_settings(
            model=merged.runner_model,
            kwargs=merged.runner_kwargs,
        )
        optimizer_model_settings = self._extract_model_settings(
            model=merged.optimizer_model,
            kwargs=merged.optimizer_kwargs,
        )

        runner_settings = runner_model_settings or None
        optimizer_settings = optimizer_model_settings or None

        self._oversight = build_oversight_manager(
            merged.oversight,
            conversation_repository=self._conversation_repo,
        )

        self._runner = RunnerAgent(
            state_manager=self._state_manager,
            conversation_repository=self._conversation_repo,
            extra_tools=runner_extra_tools,
            model_config=runner_settings,
            oversight_manager=self._oversight,
        )
        self._optimizer = OptimizerAgent(
            state_manager=self._state_manager,
            conversation_repository=self._conversation_repo,
            extra_tools=optimizer_extra_tools,
            model_config=optimizer_settings,
            oversight_manager=self._oversight,
        )

    def query(
        self,
        user_query: str,
        *,
        conversation_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> QueryResponse:
        conversation_id = conversation_id or str(uuid.uuid4())
        span_cm = (
            self._tracer.start_as_current_span("isoan.query")
            if self._tracer
            else nullcontext(None)
        )
        oversight_payload: Dict[str, Any] = {}
        oversight_manager = self._oversight if self._oversight and self._oversight.enabled else None
        if oversight_manager:
            inbound_decision = oversight_manager.scan(
                user_query,
                event_type="inbound_query",
                conversation_id=conversation_id,
                metadata={"stage": "isoan.query", "source": "user"},
            )
            oversight_payload["inbound_query"] = self._decision_payload(inbound_decision)
            if inbound_decision.is_block():
                blocked = self._blocked_message(inbound_decision)
                return QueryResponse(
                    conversation_id=conversation_id,
                    answer=blocked,
                    runner_trace=[],
                    optimizer_trace=[],
                    raw_runner={},
                    raw_optimizer={},
                    oversight=oversight_payload or None,
                )

        with span_cm as span:
            if span is not None:
                span.set_attribute("conversation_id", conversation_id)
            runner_result: RunnerResult = self._runner.query(
                conversation_id,
                user_query,
                metadata=metadata,
            )
            optimizer_outcome: OptimizerOutcome = self._optimizer.observe_runner_trace(
                conversation_id,
                runner_result.trace,
            )

        final_answer = runner_result.answer
        if oversight_manager:
            outbound_decision = oversight_manager.scan(
                final_answer,
                event_type="answer_out",
                conversation_id=conversation_id,
                metadata={"stage": "isoan.answer"},
            )
            oversight_payload["answer_out"] = self._decision_payload(outbound_decision)
            if outbound_decision.is_block():
                final_answer = self._blocked_message(outbound_decision)
            elif outbound_decision.is_review():
                final_answer = self._decorate_review(final_answer, outbound_decision.categories)

        return QueryResponse(
            conversation_id=conversation_id,
            answer=final_answer,
            runner_trace=runner_result.trace,
            optimizer_trace=optimizer_outcome.trace,
            raw_runner=runner_result.raw,
            raw_optimizer=optimizer_outcome.raw,
            oversight=oversight_payload or None,
        )

    def feedback(
        self,
        conversation_id: str,
        sender: str,
        message: str,
    ) -> FeedbackResponse:
        span_cm = (
            self._tracer.start_as_current_span("isoan.feedback")
            if self._tracer
            else nullcontext(None)
        )
        oversight_payload: Dict[str, Any] = {}
        oversight_manager = self._oversight if self._oversight and self._oversight.enabled else None
        if oversight_manager:
            inbound_decision = oversight_manager.scan(
                message,
                event_type="feedback_in",
                conversation_id=conversation_id,
                metadata={"stage": "isoan.feedback", "sender": sender},
            )
            oversight_payload["feedback_in"] = self._decision_payload(inbound_decision)
            if inbound_decision.is_block():
                blocked = self._blocked_message(inbound_decision)
                return FeedbackResponse(conversation_id=conversation_id, reply=blocked, oversight=oversight_payload or None)

        with span_cm as span:
            if span is not None:
                span.set_attribute("conversation_id", conversation_id)
                span.set_attribute("sender", sender)
            reply = self._optimizer.handle_feedback(conversation_id, sender, message)
        if oversight_manager:
            outbound_decision = oversight_manager.scan(
                reply,
                event_type="feedback_out",
                conversation_id=conversation_id,
                metadata={"stage": "isoan.feedback"},
            )
            oversight_payload["feedback_out"] = self._decision_payload(outbound_decision)
            if outbound_decision.is_block():
                reply = self._blocked_message(outbound_decision)
            elif outbound_decision.is_review():
                reply = self._decorate_review(reply, outbound_decision.categories)
        return FeedbackResponse(conversation_id=conversation_id, reply=reply, oversight=oversight_payload or None)

    def heartbeat(self) -> OptimizerOutcome:
        span_cm = (
            self._tracer.start_as_current_span("isoan.heartbeat")
            if self._tracer
            else nullcontext(None)
        )
        with span_cm:
            return self._optimizer.periodic_check()

    def conversation_record(self, conversation_id: str) -> Optional[Dict[str, Any]]:
        record = self._conversation_repo.load(conversation_id)
        return record.to_dict() if record else None

    def a2a_metadata(self) -> Dict[str, str]:
        """Return metadata consumed by the python-a2a server wrapper."""
        return {
            "name": self._agent_name,
            "description": self._agent_description,
            "version": self._agent_version,
        }

    @property
    def oversight_manager(self) -> Optional[OversightManager]:
        return self._oversight

    @staticmethod
    def _blocked_message(decision) -> str:
        rationale = decision.rationale or "Request blocked by oversight policy."
        return f"Oversight blocked the response: {rationale}"

    @staticmethod
    def _decorate_review(text: str, categories: List[str]) -> str:
        if not categories:
            return f"[Oversight review required] {text}"
        tags = ", ".join(categories)
        return f"[Oversight review: {tags}] {text}"

    @staticmethod
    def _decision_payload(decision) -> Dict[str, Any]:
        return {
            "action": decision.normalized_action(),
            "categories": list(decision.categories),
            "confidence": decision.confidence,
            "rationale": decision.rationale,
        }

    @property
    def heartbeat_interval(self) -> float:
        return self._heartbeat_interval

    def _apply_agent_config(self, cfg: AgentConfig, *, allow_state_updates: bool) -> None:
        if cfg.agent_name:
            self._agent_name = cfg.agent_name
        if cfg.agent_description:
            self._agent_description = cfg.agent_description
        if cfg.agent_version:
            self._agent_version = cfg.agent_version

        if allow_state_updates:
            if cfg.guidance:
                self._state_manager.update_guidance(cfg.guidance)
            if cfg.description:
                self._state_manager.update_description(cfg.description)
            if cfg.user_guidance:
                self._state_manager.update_user_guidance(cfg.user_guidance)
            if cfg.accessible_agents:
                self._state_manager.set_accessible_agents(cfg.accessible_agents)

        if cfg.whitelist_defined or cfg.blacklist_defined or cfg.static_agent_list_defined:
            self._state_manager.update_access_policy(
                whitelist=cfg.whitelist if cfg.whitelist_defined else None,
                blacklist=cfg.blacklist if cfg.blacklist_defined else None,
                static_agent_list=cfg.static_agent_list if cfg.static_agent_list_defined else None,
            )

    def _extract_model_settings(
        self,
        *,
        model: Optional[str],
        kwargs: Optional[Mapping[str, object]] = None,
    ) -> Dict[str, Any]:
        settings: Dict[str, Any] = {}
        if model:
            settings["model"] = model
        if kwargs:
            settings["kwargs"] = dict(kwargs)
        return settings
