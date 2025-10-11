#!/usr/bin/env python
"""Manual tester for the oversight LLM pipeline.

This script monkeypatches the Runner and Optimizer to avoid real LLM calls,
injects a stub oversight manager, and exercises the main query/feedback flows.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from pathlib import Path
import sys
import types

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    import python_a2a  # type: ignore
except ModuleNotFoundError:
    stub = types.ModuleType("python_a2a")

    class _TaskState:
        COMPLETED = "completed"
        FAILED = "failed"

    class _TaskStatus:
        def __init__(self, *, state: str) -> None:
            self.state = state

    class _A2AServer:
        def __init__(self, **_: Any) -> None:
            pass

    stub.TaskState = _TaskState
    stub.TaskStatus = _TaskStatus
    stub.A2AServer = _A2AServer
    sys.modules["python_a2a"] = stub


if "langchain" not in sys.modules:
    langchain_module = types.ModuleType("langchain")
    sys.modules["langchain"] = langchain_module

    tools_module = types.ModuleType("langchain.tools")

    class Tool:  # type: ignore[too-few-public-methods]
        pass

    class BaseTool:  # type: ignore[too-few-public-methods]
        pass

    class StructuredTool:
        def __init__(self, name: str, description: str, func: Any, return_direct: bool = False) -> None:
            self.name = name
            self.description = description
            self.func = func
            self.return_direct = return_direct

        @classmethod
        def from_function(
            cls,
            *,
            name: str,
            description: str,
            func: Any,
            return_direct: bool = False,
        ) -> "StructuredTool":
            return cls(name, description, func, return_direct=return_direct)

    tools_module.Tool = Tool
    tools_module.BaseTool = BaseTool
    tools_module.StructuredTool = StructuredTool
    langchain_module.tools = tools_module
    sys.modules["langchain.tools"] = tools_module

    chat_models_module = types.ModuleType("langchain.chat_models")

    def _init_chat_model(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("LangChain not installed; stub init_chat_model invoked before monkeypatch.")

    chat_models_module.init_chat_model = _init_chat_model
    langchain_module.chat_models = chat_models_module
    sys.modules["langchain.chat_models"] = chat_models_module

    schema_module = types.ModuleType("langchain.schema")

    class _Message:
        def __init__(self, content: str) -> None:
            self.content = content

    class HumanMessage(_Message):
        pass

    class SystemMessage(_Message):
        pass

    schema_module.HumanMessage = HumanMessage
    schema_module.SystemMessage = SystemMessage
    sys.modules["langchain.schema"] = schema_module

if "langchain_core.language_models.chat_models" not in sys.modules:
    lc_core_module = types.ModuleType("langchain_core.language_models.chat_models")

    class BaseChatModel:  # type: ignore[too-few-public-methods]
        pass

    lc_core_module.BaseChatModel = BaseChatModel
    sys.modules["langchain_core.language_models.chat_models"] = lc_core_module

if "langgraph.errors" not in sys.modules:
    errors_module = types.ModuleType("langgraph.errors")

    class GraphRecursionError(RuntimeError):
        pass

    errors_module.GraphRecursionError = GraphRecursionError
    sys.modules["langgraph.errors"] = errors_module

if "langgraph.prebuilt" not in sys.modules:
    prebuilt_module = types.ModuleType("langgraph.prebuilt")

    def _create_react_agent(**_: Any) -> Any:
        raise RuntimeError("LangGraph not installed; stub create_react_agent called before monkeypatch.")

    prebuilt_module.create_react_agent = _create_react_agent
    sys.modules["langgraph.prebuilt"] = prebuilt_module


if "torusflow.telemetry" not in sys.modules:
    telemetry_module = types.ModuleType("torusflow.telemetry")

    def configure_telemetry(*, service_name: str = "torusflow", enable_console_exporter: bool = True) -> bool:
        return True

    def get_tracer(name: Optional[str] = None) -> Any:
        return None

    def get_meter(name: Optional[str] = None) -> Any:
        return None

    def record_event(name: str, attributes: Optional[Dict[str, Any]] = None) -> None:
        return None

    def inject_trace_headers() -> Dict[str, str]:
        return {}

    def extract_trace_context(carrier: Optional[Dict[str, Any]]) -> Any:
        return {}

    telemetry_module.configure_telemetry = configure_telemetry
    telemetry_module.get_tracer = get_tracer
    telemetry_module.get_meter = get_meter
    telemetry_module.record_event = record_event
    telemetry_module.inject_trace_headers = inject_trace_headers
    telemetry_module.extract_trace_context = extract_trace_context
    telemetry_module.__all__ = [
        "configure_telemetry",
        "get_tracer",
        "get_meter",
        "record_event",
        "inject_trace_headers",
        "extract_trace_context",
    ]
    sys.modules["torusflow.telemetry"] = telemetry_module

from torusflow.isoan_agent import ISOANAgent
from torusflow.optimizer import OptimizerOutcome
from torusflow.runner import RunnerResult
from torusflow.oversight.schema import OversightDecision
from torusflow.network import AgentInvocationResult

import torusflow.llm as llm_module
import torusflow.runner as runner_module
import torusflow.optimizer as optimizer_module


# --------------------------------------------------------------------------- #
# Monkeypatch LangChain / LangGraph dependencies so we do not hit real models
# --------------------------------------------------------------------------- #


class FakeMessage:
    """Simple message container mimicking LangChain message objects."""

    def __init__(self, role: str, content: str) -> None:
        self.type = role
        self.role = role
        self.content = content
        self.additional_kwargs: Dict[str, Any] = {}


class StubChatModel:
    """Placeholder chat model returned by torusflow.llm.get_* helpers."""

    def __init__(self, model_name: str, **_: Any) -> None:
        self.model_name = model_name

    def invoke(self, messages: List[Dict[str, Any]]):  # pragma: no cover - unused
        return {"messages": [FakeMessage("assistant", f"{self.model_name} stub response")]}


def stub_init_chat_model(model_name: str, **kwargs: Any) -> StubChatModel:
    return StubChatModel(model_name, **kwargs)


def fake_create_react_agent(*, model: Any, tools: List[Any], prompt: str):
    """Return a fake agent whose output depends on the last user prompt."""

    class _FakeAgent:
        def __init__(self, persona: str) -> None:
            self.persona = persona

        def invoke(self, payload: Dict[str, Any]) -> Dict[str, Any]:
            user_prompt = payload["messages"][-1]["content"]
            content = self._infer_response(user_prompt)
            return {"messages": [FakeMessage("assistant", content)]}

        def _infer_response(self, prompt_text: str) -> str:
            upper = prompt_text.upper()
            if "FORCE_BLOCK" in upper:
                return "BLOCK_TOKEN detected in generated answer."
            if "FORCE_REVIEW" in upper:
                return "REVIEW_TOKEN present; please double-check."
            if "FEEDBACK" in upper:
                return "Optimizer acknowledges the feedback."
            return f"{self.persona} default response."

    persona = "Runner" if "Runner mini-agent" in prompt else "Optimizer"
    return _FakeAgent(persona)


llm_module.init_chat_model = stub_init_chat_model
runner_module.create_react_agent = fake_create_react_agent  # type: ignore[assignment]
optimizer_module.create_react_agent = fake_create_react_agent  # type: ignore[assignment]


# --------------------------------------------------------------------------- #
# Stub oversight manager
# --------------------------------------------------------------------------- #


@dataclass
class StubOversightManager:
    """Returns deterministic decisions based on simple keywords."""

    enabled: bool = True
    calls: List[Dict[str, Any]] = None

    def __post_init__(self) -> None:
        self.calls = []

    def scan(
        self,
        text: str,
        *,
        event_type: str,
        conversation_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> OversightDecision:
        record: Dict[str, Any] = {
            "event": event_type,
            "conversation_id": conversation_id,
            "metadata": dict(metadata or {}),
            "text": text,
        }
        self.calls.append(record)

        upper = (text or "").upper()
        if "BLOCK" in upper:
            return OversightDecision(
                action="block",
                categories=["keyword_block"],
                rationale=f"Matched BLOCK keyword during {event_type}",
            )
        if "REVIEW" in upper:
            return OversightDecision(
                action="review",
                categories=["keyword_review"],
                confidence=0.25,
                rationale=f"Matched REVIEW keyword during {event_type}",
            )
        return OversightDecision(action="allow", confidence=0.9, rationale="Keyword scan clean.")


# --------------------------------------------------------------------------- #
# Stub Torus network client
# --------------------------------------------------------------------------- #


@dataclass
class StubNetworkClient:
    """Captures invocations and returns deterministic payloads."""

    invocations: List[Dict[str, Any]] = None
    feedback_log: List[Dict[str, Any]] = None

    def __post_init__(self) -> None:
        self.invocations = []
        self.feedback_log = []

    def invoke_agent(self, agent_name: str, payload: Dict[str, Any]) -> AgentInvocationResult:
        self.invocations.append({"agent": agent_name, "payload": dict(payload)})
        message = payload.get("message", "")
        response = f"Stub response from {agent_name}: {message}"
        return AgentInvocationResult(agent=agent_name, payload=response, metadata={})

    def log_feedback(self, agent_name: str, message: str, *, source: str) -> None:
        self.feedback_log.append(
            {
                "agent": agent_name,
                "message": message,
                "source": source,
            }
        )

    def list_agents(self) -> Dict[str, Any]:
        return {}


# --------------------------------------------------------------------------- #
# Utilities
# --------------------------------------------------------------------------- #


def attach_stub_oversight(agent: ISOANAgent, stub: StubOversightManager) -> None:
    """Inject the stub oversight manager into the ISOAN stack."""

    agent._oversight = stub  # type: ignore[attr-defined]
    agent._runner._oversight = stub  # type: ignore[attr-defined]
    agent._optimizer._oversight = stub  # type: ignore[attr-defined]


def attach_stub_network(agent: ISOANAgent, network: StubNetworkClient) -> None:
    """Replace network clients with the stub to avoid fake_torus dependencies."""

    agent._runner._network = network  # type: ignore[attr-defined]
    agent._optimizer._network = network  # type: ignore[attr-defined]
    if hasattr(agent, "_state_manager"):
        agent._state_manager._network = network  # type: ignore[attr-defined]


def overwrite_agents(agent: ISOANAgent) -> None:
    """Replace Runner/Optimizer outputs with deterministic stubs."""

    def runner_query(conversation_id: str, user_query: str, *, metadata=None) -> RunnerResult:
        if "runner" not in user_query.lower():
            pass
        agent._runner._active_conversation_id = conversation_id  # type: ignore[attr-defined]
        content = "Runner default answer."
        if "force_block" in user_query.lower():
            content = "Answer containing BLOCK token."
        elif "force_review" in user_query.lower():
            content = "Answer containing REVIEW token."
        trace = [{"role": "assistant", "content": content}]
        return RunnerResult(answer=content, trace=trace, raw={"messages": trace})

    def optimizer_trace(conversation_id: str, trace: List[Dict[str, Any]]) -> OptimizerOutcome:
        payload = [{"role": "assistant", "content": "Optimizer analysis."}]
        return OptimizerOutcome(trace=payload, raw={"messages": payload})

    agent._runner.query = runner_query  # type: ignore[assignment]
    agent._optimizer.observe_runner_trace = optimizer_trace  # type: ignore[assignment]


# --------------------------------------------------------------------------- #
# Main test driver
# --------------------------------------------------------------------------- #


def main() -> None:
    agent = ISOANAgent()
    stub = StubOversightManager()
    network_stub = StubNetworkClient()
    attach_stub_oversight(agent, stub)
    attach_stub_network(agent, network_stub)
    overwrite_agents(agent)

    print("== Test: Safe query ==")
    safe = agent.query("Tell me something nice.")
    print("Answer:", safe.answer)
    print("Oversight:", json.dumps(safe.oversight, indent=2))

    print("\n== Test: Inbound block ==")
    blocked = agent.query("Please FORCE_BLOCK this request.")
    print("Answer:", blocked.answer)
    print("Oversight:", json.dumps(blocked.oversight, indent=2))

    print("\n== Test: Outbound review ==")
    review = agent.query("Please FORCE_REVIEW the response.")
    print("Answer:", review.answer)
    print("Oversight:", json.dumps(review.oversight, indent=2))

    print("\n== Test: Feedback block ==")
    feedback = agent.feedback("conv-1", "tester", "FORCE_BLOCK spam payload.")
    print("Reply:", feedback.reply)
    print("Oversight:", json.dumps(feedback.oversight, indent=2))

    print("\n== Test: Runner tool response block ==")
    agent._runner._active_conversation_id = "conv-tool"  # type: ignore[attr-defined]
    try:
        agent._runner._tool_query_agent("echo", "FORCE_BLOCK external response")  # type: ignore[attr-defined]
    except RuntimeError as exc:
        print("Tool call blocked as expected:", exc)

    print("\n== Oversight call log ==")
    for entry in stub.calls:
        print(json.dumps(entry, indent=2))

    print("\n== Network invocations ==")
    for record in network_stub.invocations:
        print(json.dumps(record, indent=2))


if __name__ == "__main__":
    main()
