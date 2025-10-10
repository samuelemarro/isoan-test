"""Implementation of the Optimizer mini-agent."""

from __future__ import annotations

import json
import logging
from contextlib import nullcontext
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional

from langchain.tools import BaseTool, StructuredTool
from langgraph.errors import GraphRecursionError
from langgraph.prebuilt import create_react_agent

from torusflow.llm import get_optimizer_model
from torusflow.models import FeedbackRecord, utcnow
from torusflow.oversight import OversightManager
from torusflow.network import TorusNetworkClient
from torusflow.state import SharedStateManager
from torusflow.storage import ConversationRepository
from torusflow.telemetry import configure_telemetry, get_tracer, record_event

OPTIMIZER_PROMPT = """You are the Optimizer mini-agent for a TorusFlow ISOAN.
You receive runner traces and external feedback. Use the available tools to adjust
configuration, curate guidance, and send feedback when appropriate.

User guidance (immutable; never change behavior contrary to this):
{user_guidance}

Current configuration snapshot:
{configuration}

Runner trace insights:
{runner_trace}
"""

FEEDBACK_PROMPT = """You have received feedback from another agent.
Sender: {sender}
Conversation ID: {conversation_id}
Feedback message: {message}

Current configuration snapshot:
{configuration}

Compose a response (if appropriate) using the `respond_to_feedback` tool.
You may also adjust configuration via tools if the feedback warrants it.
"""


@dataclass
class OptimizerOutcome:
    """Captures optimizer execution output for logging."""

    trace: List[Dict[str, Any]]
    raw: Dict[str, Any]


class OptimizerAgent:
    """Coordinates configuration updates and feedback flows."""

    def __init__(
        self,
        *,
        state_manager: Optional[SharedStateManager] = None,
        conversation_repository: Optional[ConversationRepository] = None,
        network_client: Optional[TorusNetworkClient] = None,
        extra_tools: Optional[Iterable[BaseTool]] = None,
        model_config: Optional[Dict[str, Any]] = None,
        oversight_manager: Optional[OversightManager] = None,
    ) -> None:
        configure_telemetry()
        self._state_manager = state_manager or SharedStateManager()
        self._conversation_repo = conversation_repository or ConversationRepository()
        self._network = network_client or TorusNetworkClient()
        self._latest_feedback_response: Optional[str] = None
        self._tracer = get_tracer("torusflow.optimizer")
        self._oversight = oversight_manager
        self._logger = logging.getLogger("torusflow.optimizer")
        self._active_conversation_id: Optional[str] = None

        tools: List[BaseTool] = [
            StructuredTool.from_function(
                name="update_guidance",
                description="Update the optimizer guidance shown to the Runner.",
                func=self._tool_update_guidance,
            ),
            StructuredTool.from_function(
                name="set_accessible_agents",
                description="Set the agents accessible to the Runner (comma separated names).",
                func=self._tool_set_accessible_agents,
            ),
            StructuredTool.from_function(
                name="set_agent_weight",
                description="Set the utility weight for a specific agent.",
                func=self._tool_set_agent_weight,
            ),
            StructuredTool.from_function(
                name="adjust_agent_weight",
                description="Adjust (delta) the utility weight for a specific agent.",
                func=self._tool_adjust_agent_weight,
            ),
            StructuredTool.from_function(
                name="update_description",
                description="Update the public description of this agent.",
                func=self._tool_update_description,
            ),
            StructuredTool.from_function(
                name="send_feedback",
                description="Send feedback to another agent on the network.",
                func=self._tool_send_feedback,
            ),
            StructuredTool.from_function(
                name="respond_to_feedback",
                description="Provide a textual response to the active feedback thread.",
                func=self._tool_respond_to_feedback,
                return_direct=True,
            ),
            StructuredTool.from_function(
                name="query_agent",
                description="Query another agent if additional context is needed.",
                func=self._tool_query_agent,
            ),
            StructuredTool.from_function(
                name="search_history",
                description="Search previous conversations for a keyword. Args: query (str), limit (int, optional).",
                func=self._tool_search_history,
            ),
            StructuredTool.from_function(
                name="sample_history",
                description="Sample prior conversations for review. Args: count (int, optional).",
                func=self._tool_sample_history,
            ),
            StructuredTool.from_function(
                name="get_conversation",
                description="Retrieve a full conversation record by ID.",
                func=self._tool_get_conversation,
            ),
            StructuredTool.from_function(
                name="annotate_conversation",
                description="Attach an annotation to a conversation. Args: conversation_id (str), note (str).",
                func=self._tool_annotate_conversation,
            ),
        ]

        tool_collection = list(tools)
        if extra_tools:
            tool_collection.extend(list(extra_tools))
        self._agent = create_react_agent(
            model=get_optimizer_model(model_config=model_config),
            tools=tool_collection,
            prompt=OPTIMIZER_PROMPT # TODO: Is it normal that it's not using format here? Should it even be using the optimizer prompt?
        )

    def current_configuration(self) -> Dict[str, Any]:
        state = self._state_manager.load_state()
        agent_list = {
            name: {
                **state.agents[name].to_dict(),
                "weight": round(state.weights.get(name, 0.0), 3),
            }
            for name in state.accessible_agents
            if name in state.agents
        }
        return {
            "agent_list": agent_list,
            "guidance": state.guidance,
            "weights": dict(state.weights),
            "catalog": {name: metadata.to_dict() for name, metadata in state.agents.items()},
            "whitelist": list(state.whitelist),
            "blacklist": list(state.blacklist),
            "static_agent_list": state.static_agent_list,
        }

    # Public API -----------------------------------------------------------
    def observe_runner_trace(
        self,
        conversation_id: str,
        trace: Iterable[Dict[str, Any]],
    ) -> OptimizerOutcome:
        trace_list = list(trace)
        if not trace_list:
            return OptimizerOutcome(trace=[], raw={})
        state = self._state_manager.load_state()
        configuration = self._state_payload(state)
        runner_trace = json.dumps(trace_list, indent=2)
        prompt = OPTIMIZER_PROMPT.format(
            user_guidance=state.user_guidance,
            configuration=json.dumps(configuration, indent=2),
            runner_trace=runner_trace,
        )

        span_cm = (
            self._tracer.start_as_current_span("optimizer.observe_trace")
            if self._tracer
            else nullcontext(None)
        )
        self._active_conversation_id = conversation_id
        try:
            with span_cm as span:
                if span is not None:
                    span.set_attribute("conversation_id", conversation_id)
                try:
                    response = self._agent.invoke({"messages": [{"role": "user", "content": prompt}]})
                except GraphRecursionError as exc:
                    if span is not None:
                        span.record_exception(exc)
                    record_event(
                        "optimizer.recursion_limit",
                        {
                            "conversation_id": conversation_id,
                            "message": str(exc),
                            "stage": "observe_trace",
                        },
                    )
                    raise
                formatted = self._format_trace(response)
                self._conversation_repo.upsert(
                    conversation_id,
                    lambda record: record.append_optimizer_action(
                        {
                            "type": "runner_trace_review",
                            "trace": formatted,
                        }
                    ),
                )
                self._record_trace_events(conversation_id, formatted, stage="observe_trace")
                return OptimizerOutcome(trace=formatted, raw=response)
        finally:
            self._active_conversation_id = None

    def periodic_check(self) -> OptimizerOutcome:
        state = self._state_manager.refresh_from_network()
        prompt = (
            "Perform a maintenance review. Consider whether agent accessibility and "
            "weights align with recent performance."
        )
        span_cm = (
            self._tracer.start_as_current_span("optimizer.periodic_check")
            if self._tracer
            else nullcontext(None)
        )
        with span_cm:
            response = self._agent.invoke(
                {
                    "messages": [
                        {
                            "role": "user",
                            "content": OPTIMIZER_PROMPT.format(
                                user_guidance=state.user_guidance,
                                configuration=json.dumps(self._state_payload(state), indent=2),
                                runner_trace=prompt,
                            ),
                        }
                    ]
                }
            )
            formatted = self._format_trace(response)
            return OptimizerOutcome(trace=formatted, raw=response)

    def handle_feedback(
        self,
        conversation_id: str,
        sender: str,
        message: str,
    ) -> str:
        feedback_record = FeedbackRecord(sender=sender, message=message)
        self._conversation_repo.append_feedback(conversation_id, feedback_record)
        state = self._state_manager.load_state()
        prompt = FEEDBACK_PROMPT.format(
            sender=sender,
            conversation_id=conversation_id,
            message=message,
            configuration=json.dumps(self._state_payload(state), indent=2),
        )
        self._latest_feedback_response = None
        span_cm = (
            self._tracer.start_as_current_span("optimizer.handle_feedback")
            if self._tracer
            else nullcontext(None)
        )
        self._active_conversation_id = conversation_id
        try:
            with span_cm as span:
                if span is not None:
                    span.set_attribute("conversation_id", conversation_id)
                    span.set_attribute("sender", sender)
                try:
                    response = self._agent.invoke({"messages": [{"role": "user", "content": prompt}]})
                except GraphRecursionError as exc:
                    if span is not None:
                        span.record_exception(exc)
                    record_event(
                        "optimizer.recursion_limit",
                        {
                            "conversation_id": conversation_id,
                            "message": str(exc),
                            "stage": "feedback",
                        },
                    )
                    raise
                formatted = self._format_trace(response)
                self._record_trace_events(conversation_id, formatted, stage="feedback")
                reply = self._latest_feedback_response or self._extract_last_assistant(formatted)
                if reply:

                    def _mutate(record):
                        if record.feedback:
                            record.feedback[-1].response = reply
                            record.feedback[-1].resolved_at = utcnow()
                            record.append_optimizer_action(
                                {
                                    "type": "feedback_response",
                                    "trace": formatted,
                                    "response": reply,
                                }
                            )

                    self._conversation_repo.upsert(conversation_id, _mutate)
                return reply or ""
        finally:
            self._active_conversation_id = None

    # Tool implementations -------------------------------------------------
    def _tool_update_guidance(self, guidance: str) -> str:
        state = self._state_manager.update_guidance(guidance)
        return f"Guidance updated at {state.updated_at}."

    def _tool_set_accessible_agents(self, agent_names: str) -> str:
        names = self._parse_agent_names(agent_names)
        state = self._state_manager.set_accessible_agents(names)
        return "Accessible agents now: " + ", ".join(state.accessible_agents)

    def _tool_set_agent_weight(self, agent_name: str, weight: str) -> str:
        value = float(weight)
        state = self._state_manager.update_agent_weight(agent_name, value)
        return f"Weight for {agent_name} set to {state.weights.get(agent_name):.2f}."

    def _tool_adjust_agent_weight(self, agent_name: str, delta: str) -> str:
        adjustment = float(delta)
        state = self._state_manager.load_state()
        current = state.weights.get(agent_name, 1.0)
        new_value = max(0.1, current + adjustment)
        state = self._state_manager.update_agent_weight(agent_name, new_value)
        return f"Weight for {agent_name} adjusted to {state.weights.get(agent_name):.2f}."

    def _tool_update_description(self, description: str) -> str:
        state = self._state_manager.update_description(description)
        return f"Description updated at {state.updated_at}."

    def _tool_send_feedback(self, agent_name: str, message: str, conversation_id: str | None = None) -> str:
        source = conversation_id or "optimizer"
        decision = self._scan_with_oversight(
            message,
            event_type="feedback_out",
            metadata={"agent": agent_name, "stage": "optimizer.send_feedback"},
        )
        if decision and decision.is_block():
            raise RuntimeError(
                f"Oversight blocked outgoing feedback ({', '.join(decision.categories) or 'uncategorised'})"
            )
        if decision and decision.is_review():
            message = self._decorate_with_review(message, decision.categories)
        self._network.log_feedback(agent_name, message, source=source)
        return "Feedback dispatched."

    def _tool_respond_to_feedback(self, response: str) -> str:
        decision = self._scan_with_oversight(
            response,
            event_type="feedback_out",
            metadata={"stage": "optimizer.respond_to_feedback"},
        )
        if decision and decision.is_block():
            raise RuntimeError(
                f"Oversight blocked feedback response ({', '.join(decision.categories) or 'uncategorised'})"
            )
        if decision and decision.is_review():
            response = self._decorate_with_review(response, decision.categories)
        self._latest_feedback_response = response
        return response

    def _tool_query_agent(self, agent_name: str, message: str) -> str:
        result = self._network.invoke_agent(agent_name, {"message": message})
        payload = str(result.payload)
        decision = self._scan_with_oversight(
            payload,
            event_type="tool_response",
            metadata={"agent": agent_name, "stage": "optimizer.query_agent"},
        )
        if decision and decision.is_block():
            raise RuntimeError(
                f"Oversight blocked optimizer tool response ({', '.join(decision.categories) or 'uncategorised'})"
            )
        if decision and decision.is_review():
            return self._decorate_with_review(payload, decision.categories)
        return payload

    def _tool_search_history(self, query: str, limit: str = "5") -> str:
        try:
            limit_value = max(1, int(limit))
        except (ValueError, TypeError):
            limit_value = 5
        matches = self._conversation_repo.find_conversations(query, limit=limit_value)
        return json.dumps(matches, indent=2)

    def _tool_sample_history(self, count: str = "3") -> str:
        try:
            count_value = max(1, int(count))
        except (ValueError, TypeError):
            count_value = 3
        samples = self._conversation_repo.sample_conversations(count=count_value)
        return json.dumps(samples, indent=2)

    def _tool_get_conversation(self, conversation_id: str) -> str:
        record = self._conversation_repo.load(conversation_id)
        if not record:
            return json.dumps({"error": "conversation not found", "conversation_id": conversation_id}, indent=2)
        return json.dumps(record.to_dict(), indent=2)

    def _tool_annotate_conversation(self, conversation_id: str, note: str) -> str:
        annotation = {
            "note": note,
            "author": "optimizer",
            "created_at": utcnow(),
        }
        record = self._conversation_repo.annotate_conversation(conversation_id, annotation)
        return json.dumps(
            {
                "conversation_id": conversation_id,
                "annotation": annotation,
                "annotation_count": len(record.annotations),
            },
            indent=2,
        )

    # Helpers ---------------------------------------------------------------
    def _format_trace(self, result: Dict[str, Any]) -> List[Dict[str, Any]]:
        messages = result.get("messages") if isinstance(result, dict) else None
        if not messages:
            return []
        formatted: List[Dict[str, Any]] = []
        for message in messages:
            role = getattr(message, "type", getattr(message, "role", "unknown"))
            role_alias = {"ai": "assistant", "human": "user", "tool": "tool"}
            normalized_role = role_alias.get(role, role)
            content = getattr(message, "content", "")
            entry: Dict[str, Any] = {"role": normalized_role, "content": content}
            tool_calls = getattr(message, "additional_kwargs", {}).get("tool_calls", [])
            if tool_calls:
                entry["tool_calls"] = [
                    {"name": call.get("name"), "args": call.get("args", {})}
                    for call in tool_calls
                ]
            name = getattr(message, "name", None)
            if name:
                entry["name"] = name
            formatted.append(entry)
        return formatted

    def _state_payload(self, state) -> Dict[str, Any]:
        return {
            "accessible_agents": state.accessible_agents,
            "weights": state.weights,
            "guidance": state.guidance,
            "description": state.description,
            "catalog": {name: metadata.to_dict() for name, metadata in state.agents.items()},
            "whitelist": state.whitelist,
            "blacklist": state.blacklist,
            "static_agent_list": state.static_agent_list,
        }

    def _scan_with_oversight(
        self,
        text: str,
        *,
        event_type: str,
        metadata: Optional[Dict[str, Any]] = None,
    ):
        if not text:
            return None
        if not self._oversight or not self._oversight.enabled:
            return None
        try:
            return self._oversight.scan(
                text,
                event_type=event_type,
                conversation_id=self._active_conversation_id,
                metadata=metadata or {},
            )
        except Exception as exc:  # pragma: no cover - resilience
            self._logger.warning("Oversight scan failed in optimizer for event '%s': %s", event_type, exc)
            return None

    @staticmethod
    def _decorate_with_review(text: str, categories: List[str]) -> str:
        if not categories:
            return f"[OVERSIGHT REVIEW] {text}"
        tag = ", ".join(categories)
        return f"[OVERSIGHT REVIEW: {tag}] {text}"

    def _parse_agent_names(self, names: str) -> List[str]:
        return [name.strip() for name in names.split(",") if name.strip()]

    def _extract_last_assistant(self, trace: List[Dict[str, Any]]) -> str:
        for item in reversed(trace):
            if item.get("role") == "assistant" and item.get("content"):
                return str(item["content"])
        return ""

    def _record_trace_events(
        self,
        conversation_id: str,
        trace: List[Dict[str, Any]],
        *,
        stage: str,
    ) -> None:
        for index, item in enumerate(trace):
            content = str(item.get("content", ""))
            payload = {
                "conversation_id": conversation_id,
                "stage": stage,
                "sequence": index,
                "role": item.get("role", "unknown"),
                "content.size": len(content),
                "content": content,
            }
            tool_calls = item.get("tool_calls")
            if tool_calls:
                payload["tool_call.count"] = len(tool_calls)
                payload["tool_call.names"] = [
                    str(call.get("name") or "") for call in tool_calls
                ]
                payload["tool_call.args_json"] = [
                    json.dumps(call.get("args", {}), sort_keys=True)
                    for call in tool_calls
                ]
            if payload["role"] == "assistant":
                # Heuristic to label assistant messages so downstream telemetry can distinguish
                # between chain-of-thought, tool dispatch, and final responses.
                phase = "final" if any(
                    call.get("name") == "respond_to_feedback"
                    for call in item.get("tool_calls", [])
                ) else ("action" if tool_calls else "thought")
                payload["llm.phase"] = phase
            if "name" in item:
                payload["name"] = str(item["name"])
            record_event("optimizer.trace.message", payload)
