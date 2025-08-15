"""Implementation of the Runner mini-agent."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional

from langchain.tools import BaseTool, StructuredTool
from langgraph.prebuilt import create_react_agent

from torusflow.llm import get_runner_model
from torusflow.memory import LongTermMemory
from torusflow.models import ConversationRecord
from torusflow.network import TorusNetworkClient
from torusflow.state import SharedStateManager
from torusflow.storage import ConversationRepository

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
    ) -> None:
        self._state_manager = state_manager or SharedStateManager()
        self._conversation_repo = conversation_repository or ConversationRepository()
        self._network = network_client or TorusNetworkClient()
        memory_file = memory_path or "./.torusflow/runner_memory.json"
        self._memory = LongTermMemory(memory_file)

        self._latest_answer: Optional[str] = None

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

        messages = [{"role": "user", "content": prompt}]
        response = self._agent.invoke({"messages": messages})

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
        self._latest_answer = None
        return RunnerResult(answer=answer, trace=trace, raw=response)

    # Tool implementations -------------------------------------------------
    def _tool_query_agent(self, agent_name: str, message: str) -> str:
        result = self._network.invoke_agent(agent_name, {"message": message})
        return str(result.payload)

    def _tool_store_memory(self, content: str, *, tags: Optional[List[str]] = None) -> str:
        self._memory.append(content, tags=tags)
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
