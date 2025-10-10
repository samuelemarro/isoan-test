"""Implementation of the Runner mini-agent."""

from __future__ import annotations

import json
import logging
from contextlib import nullcontext
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional

from langchain.tools import BaseTool, StructuredTool
from langgraph.errors import GraphRecursionError
from langgraph.prebuilt import create_react_agent

from torusflow.llm import get_runner_model
from torusflow.memory import LongTermMemory
from torusflow.models import ConversationRecord
from torusflow.oversight import OversightManager
from torusflow.network import TorusNetworkClient
from torusflow.state import SharedStateManager
from torusflow.storage import ConversationRepository
from torusflow.telemetry import configure_telemetry, get_tracer, record_event

RUNNER_PROMPT = """You are the Runner mini-agent inside a TorusFlow ISOAN node.
You must always pursue the user's goal while respecting optimizer guidance,
accessible agent policies, and Torus network constraints.

Accessible agents you may call via the `query_agent` tool:
{agent_listing}

Optimizer guidance (non-binding but informative):
{guidance}

User query:
{user_query}
"""


@dataclass
class RunnerResult:
    answer: str
    trace: List[Dict[str, Any]]
    raw: Dict[str, Any]


class RunnerAgent:
    """LangGraph-powered agent responsible for fulfilling user queries."""

    def __init__(
        self,
        *,
        state_manager: Optional[SharedStateManager] = None,
        conversation_repository: Optional[ConversationRepository] = None,
        network_client: Optional[TorusNetworkClient] = None,
        memory_path: Optional[str] = None,
        extra_tools: Optional[Iterable[BaseTool]] = None,
        model_config: Optional[Dict[str, Any]] = None,
        oversight_manager: Optional[OversightManager] = None,
    ) -> None:
        configure_telemetry()
        self._state_manager = state_manager or SharedStateManager()
        self._conversation_repo = conversation_repository or ConversationRepository()
        self._network = network_client or TorusNetworkClient()
        memory_file = memory_path or "./.torusflow/runner_memory.json"
        self._memory = LongTermMemory(memory_file)
        self._tracer = get_tracer("torusflow.runner")

        self._latest_answer: Optional[str] = None
        self._active_conversation_id: Optional[str] = None
        self._oversight = oversight_manager
        self._logger = logging.getLogger("torusflow.runner")

        tools: List[BaseTool] = [
            StructuredTool.from_function(
                name="query_agent",
                description=(
                    "Query another agent on the Torus network. "
                    "Arguments: agent_name (str), message (str)."
                ),
                func=self._tool_query_agent,
            ),
            StructuredTool.from_function(
                name="store_memory",
                description="Persist information for future Runner invocations.",
                func=self._tool_store_memory,
            ),
            StructuredTool.from_function(
                name="retrieve_memory",
                description="Retrieve the most recent long-term memory entries.",
                func=self._tool_retrieve_memory,
            ),
            StructuredTool.from_function(
                name="provide_answer",
                description="Deliver the final answer for the current query.",
                func=self._tool_provide_answer,
                return_direct=True,
            ),
        ]
        tool_collection = list(tools)
        if extra_tools:
            tool_collection.extend(list(extra_tools))
        self._agent = create_react_agent(
            model=get_runner_model(model_config=model_config),
            tools=tool_collection,
            prompt=RUNNER_PROMPT,
        )

    def query(
        self,
        conversation_id: str,
        user_query: str,
        *,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> RunnerResult:
        state = self._state_manager.load_state_for_runner()
        agent_listing = self._format_agent_listing(state.accessible_agents, state)
        prompt = RUNNER_PROMPT.format(
            agent_listing=agent_listing,
            guidance=state.guidance or "No additional guidance.",
            user_query=user_query,
        )

        def _initialize(record: ConversationRecord) -> None:
            if not record.request:
                record.request = {
                    "query": user_query,
                    "metadata": metadata or {},
                }

        self._conversation_repo.upsert(conversation_id, _initialize)

        span_cm = (
            self._tracer.start_as_current_span("runner.query")
            if self._tracer
            else nullcontext(None)
        )
        self._active_conversation_id = conversation_id
        try:
            with span_cm as span:
                if span is not None:
                    span.set_attribute("conversation_id", conversation_id)
                    span.set_attribute("runner.accessible_agents", ",".join(state.accessible_agents))
                    span.set_attribute("runner.guidance.size", len(state.guidance))
                messages = [{"role": "user", "content": prompt}]
                try:
                    response = self._agent.invoke({"messages": messages})
                except GraphRecursionError as exc:
                    if span is not None:
                        span.record_exception(exc)
                    record_event(
                        "runner.recursion_limit",
                        {
                            "conversation_id": conversation_id,
                            "message": str(exc),
                            "guidance": state.guidance,
                            "accessible_agents": ",".join(state.accessible_agents),
                        },
                    )
                    raise

                trace = self._format_trace(response)
                answer = self._latest_answer
                if not answer:
                    for item in reversed(trace):
                        if item.get("role") in {"assistant", "ai"} and item.get("content"):
                            answer = str(item["content"])
                            break
                answer = answer or ""
                self._conversation_repo.upsert(
                    conversation_id,
                    lambda record: record.append_runner_trace(trace),
                )
                self._record_trace_events(conversation_id, trace)
                record_event(
                    "runner.answer",
                    {
                        "conversation_id": conversation_id,
                        "answer.size": len(answer),
                        "answer": answer,
                    },
                )
                self._latest_answer = None
                return RunnerResult(answer=answer, trace=trace, raw=response)
        finally:
            self._active_conversation_id = None

    # Tool implementations -------------------------------------------------
    def _tool_query_agent(self, agent_name: str, message: str) -> str:
        span_cm = (
            self._tracer.start_as_current_span("runner.tool.query_agent")
            if self._tracer
            else nullcontext(None)
        )
        with span_cm as span:
            if span is not None:
                span.set_attribute("agent", agent_name)
            result = self._network.invoke_agent(agent_name, {"message": message})
            if span is not None:
                span.set_attribute("response.length", len(str(result.payload)))
        payload = str(result.payload)
        decision = self._scan_with_oversight(
            payload,
            event_type="tool_response",
            metadata={"agent": agent_name, "stage": "runner.tool.query_agent"},
        )
        if decision and decision.is_block():
            raise RuntimeError(
                f"External agent response blocked by oversight ({', '.join(decision.categories) or 'unknown reason'})"
            )
        if decision and decision.is_review():
            return self._decorate_with_review(payload, decision.categories)
        return payload

    def _tool_store_memory(self, content: str, *, tags: Optional[List[str]] = None) -> str:
        entry = self._memory.append(content, tags=tags)
        record_event(
            "runner.store_memory",
            {
                "timestamp": entry.timestamp,
                "tags": ",".join(entry.tags),
            },
        )
        return "Memory stored."

    def _tool_retrieve_memory(self, limit: int = 5) -> str:
        entries = self._memory.list_entries(limit=limit)
        formatted = [f"[{entry.timestamp}] {entry.content}" for entry in entries]
        return "\n".join(formatted) if formatted else "No memory entries."

    def _tool_provide_answer(self, answer: str) -> str:
        self._latest_answer = answer
        return answer

    # Helpers ---------------------------------------------------------------
    def _format_agent_listing(
        self,
        agent_names: Iterable[str],
        state,
    ) -> str:
        lines = []
        for name in agent_names:
            metadata = state.agents.get(name)
            if not metadata:
                continue
            capabilities = ", ".join(metadata.capabilities)
            lines.append(
                f"- {name}: {metadata.description} | capabilities: {capabilities}"
            )
        if not lines:
            return "- No agents currently available"
        return "\n".join(lines)

    def _format_trace(self, result: Dict[str, Any]) -> List[Dict[str, Any]]:
        messages = result.get("messages") if isinstance(result, dict) else None
        if not messages:
            return []
        formatted: List[Dict[str, Any]] = []
        for message in messages:
            role = getattr(message, "type", getattr(message, "role", "unknown"))
            content = getattr(message, "content", "")
            role_alias = {"ai": "assistant", "human": "user", "tool": "tool"}
            normalized_role = role_alias.get(role, role)
            entry: Dict[str, Any] = {
                "role": normalized_role,
                "content": content,
            }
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

    def _record_trace_events(self, conversation_id: str, trace: List[Dict[str, Any]]) -> None:
        for index, item in enumerate(trace):
            content = str(item.get("content", ""))
            payload = {
                "conversation_id": conversation_id,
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
                # Tag assistant turns to make reasoning vs. action vs. final answers visible in telemetry.
                phase = "final" if any(
                    call.get("name") == "provide_answer"
                    for call in item.get("tool_calls", [])
                ) else ("action" if tool_calls else "thought")
                payload["llm.phase"] = phase
            if "name" in item:
                payload["name"] = str(item["name"])
            record_event("runner.trace.message", payload)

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
            self._logger.warning("Oversight scan failed in runner for event '%s': %s", event_type, exc)
            return None

    @staticmethod
    def _decorate_with_review(text: str, categories: List[str]) -> str:
        if not categories:
            return f"[OVERSIGHT REVIEW] {text}"
        tag = ", ".join(categories)
        return f"[OVERSIGHT REVIEW: {tag}] {text}"
