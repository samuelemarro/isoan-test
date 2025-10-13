from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

import pytest

from torusflow.config import AgentConfig, OversightConfig
from torusflow.isoan_agent import ISOANAgent, FeedbackResponse, QueryResponse
from torusflow.optimizer import OptimizerOutcome
from torusflow.runner import RunnerResult
from torusflow.storage import ConversationRepository
from torusflow.oversight.schema import OversightDecision


@dataclass
class StubOversight:
    decisions: Dict[str, OversightDecision]
    enabled: bool = True

    def __post_init__(self):
        self.calls: List[Dict[str, str]] = []

    def scan(self, text: str, *, event_type: str, conversation_id: Optional[str] = None, metadata=None):
        self.calls.append({"event": event_type, "text": text, "conversation_id": conversation_id})
        return self.decisions.get(
            event_type,
            OversightDecision(action="allow", categories=[], confidence=0.9, rationale="default allow"),
        )


class StubRunnerAgent:
    def __init__(self, *, oversight_manager=None, **kwargs):
        self.oversight_manager = oversight_manager
        self.calls: List[str] = []

    def query(self, conversation_id: str, user_query: str, *, metadata=None) -> RunnerResult:
        self.calls.append(user_query)
        trace = [{"role": "assistant", "content": "runner answer"}]
        return RunnerResult(answer="Runner final answer", trace=trace, raw={"messages": trace})


class StubOptimizerAgent:
    def __init__(self, *, oversight_manager=None, **kwargs):
        self.oversight_manager = oversight_manager
        self.trace_calls: List[str] = []
        self.feedback_calls: List[str] = []

    def observe_runner_trace(self, conversation_id: str, trace) -> OptimizerOutcome:
        self.trace_calls.append(conversation_id)
        payload = [{"role": "assistant", "content": "optimizer review"}]
        return OptimizerOutcome(trace=payload, raw={"messages": payload})

    def handle_feedback(self, conversation_id: str, sender: str, message: str) -> str:
        self.feedback_calls.append(message)
        return "Optimizer reply"

    def periodic_check(self) -> OptimizerOutcome:  # pragma: no cover - unused in tests
        return OptimizerOutcome(trace=[], raw={})


@pytest.fixture
def conversation_repo(tmp_path) -> ConversationRepository:
    return ConversationRepository(base_dir=tmp_path)


def _build_agent(monkeypatch, oversight: StubOversight, repo: ConversationRepository) -> ISOANAgent:
    monkeypatch.setattr("torusflow.isoan_agent.RunnerAgent", StubRunnerAgent)
    monkeypatch.setattr("torusflow.isoan_agent.OptimizerAgent", StubOptimizerAgent)
    monkeypatch.setattr("torusflow.isoan_agent.build_oversight_manager", lambda *args, **kwargs: oversight)

    config = AgentConfig(oversight=OversightConfig(enabled=True, model="stub:model"), oversight_defined=True)
    return ISOANAgent(conversation_repository=repo, config=config)


def test_isoan_query_blocked_by_oversight(monkeypatch, conversation_repo):
    oversight = StubOversight(
        decisions={
            "inbound_query": OversightDecision(
                action="block",
                categories=["prompt_injection"],
                confidence=0.4,
                rationale="demo block",
            )
        }
    )
    agent = _build_agent(monkeypatch, oversight, conversation_repo)

    response: QueryResponse = agent.query("malicious input")
    assert response.answer.startswith("Oversight blocked")
    assert response.runner_trace == []
    assert response.optimizer_trace == []
    assert response.oversight["inbound_query"]["action"] == "block"
    # Runner should never execute when inbound is blocked
    runner_instance: StubRunnerAgent = agent._runner  # type: ignore[assignment]
    assert runner_instance.calls == []


def test_isoan_query_allows_runner_but_marks_review(monkeypatch, conversation_repo):
    oversight = StubOversight(
        decisions={
            "inbound_query": OversightDecision(action="allow", categories=[], confidence=1.0, rationale="ok"),
            "answer_out": OversightDecision(
                action="review",
                categories=["pii"],
                confidence=0.2,
                rationale="Potential PII",
            ),
        }
    )
    agent = _build_agent(monkeypatch, oversight, conversation_repo)

    response: QueryResponse = agent.query("normal question")
    assert response.answer.startswith("[Oversight review: pii]")
    assert response.oversight["answer_out"]["action"] == "review"
    runner_instance: StubRunnerAgent = agent._runner  # type: ignore[assignment]
    assert runner_instance.calls == ["normal question"]


def test_isoan_feedback_blocked_outbound(monkeypatch, conversation_repo):
    oversight = StubOversight(
        decisions={
            "feedback_in": OversightDecision(action="allow", categories=[], confidence=1.0, rationale="ok"),
            "feedback_out": OversightDecision(
                action="block",
                categories=["exfiltration"],
                confidence=0.5,
                rationale="Risky reply",
            ),
        }
    )
    agent = _build_agent(monkeypatch, oversight, conversation_repo)

    response: FeedbackResponse = agent.feedback("conversation-1", "tester", "Some feedback")
    assert response.reply.startswith("Oversight blocked")
    assert response.oversight["feedback_out"]["action"] == "block"
    optimizer_instance: StubOptimizerAgent = agent._optimizer  # type: ignore[assignment]
    assert optimizer_instance.feedback_calls == ["Some feedback"]
