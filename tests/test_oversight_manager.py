import json
import pytest

from types import SimpleNamespace

from torusflow.config import OversightConfig
from torusflow.oversight.manager import OversightDecision, OversightManager
from torusflow.oversight.service import DEFAULT_MODEL, DEFAULT_TIMEOUT_MS, OversightService
from torusflow.oversight.schema import OversightContext
from torusflow.storage import ConversationRepository


class DummyModel:
    def __init__(self):
        self.calls = 0

    def invoke(self, messages):
        self.calls += 1
        payload = {
            "action": "block",
            "categories": ["jailbreak"],
            "confidence": 0.95,
            "rationale": "Detected jailbreak signature.",
        }
        return SimpleNamespace(content=json.dumps(payload))


def test_oversight_service_parses_model_response(monkeypatch):
    dummy = DummyModel()

    def fake_init_chat_model(model_name, **kwargs):
        assert model_name == DEFAULT_MODEL
        assert kwargs["timeout"] == pytest.approx(DEFAULT_TIMEOUT_MS / 1000)
        return dummy

    monkeypatch.setattr("torusflow.oversight.service.init_chat_model", fake_init_chat_model)

    service = OversightService()
    context = OversightContext(event_type="inbound_query", conversation_id="abc")
    decision = service.scan("suspicious prompt", context)

    assert dummy.calls == 1
    assert decision.action == "block"
    assert decision.categories == ["jailbreak"]
    assert decision.confidence == 0.95
    assert "jailbreak" in decision.rationale.lower()


def test_oversight_service_handles_invalid_response(monkeypatch):
    class BrokenModel:
        def invoke(self, messages):
            return SimpleNamespace(content="not-json")

    monkeypatch.setattr("torusflow.oversight.service.init_chat_model", lambda *args, **kwargs: BrokenModel())
    service = OversightService(model="openai:gpt-4o-mini")
    context = OversightContext(event_type="answer_out", conversation_id="conv")
    decision = service.scan("benign text", context)
    assert decision.action == "review"
    assert decision.rationale


def test_oversight_manager_caches_and_records_annotations(tmp_path, monkeypatch):
    annotations_repo = ConversationRepository(base_dir=tmp_path)

    class StubService:
        def __init__(self, *args, **kwargs):
            self.calls = 0

        def scan(self, text, context):
            self.calls += 1
            return OversightDecision(
                action="allow",
                categories=[],
                confidence=0.8,
                rationale="stub allow",
            )

    stub_service = StubService()
    monkeypatch.setattr("torusflow.oversight.manager.OversightService", lambda *args, **kwargs: stub_service)

    config = OversightConfig(enabled=True, model="stub:model")
    manager = OversightManager(config=config, conversation_repository=annotations_repo)

    ctx_kwargs = dict(event_type="answer_out", conversation_id="conversation-1")
    decision_one = manager.scan("hello world", **ctx_kwargs)
    decision_two = manager.scan("hello world", **ctx_kwargs)

    assert decision_one.action == decision_two.action == "allow"
    assert stub_service.calls == 1

    record = annotations_repo.load("conversation-1")
    assert record is not None
    assert len(record.annotations) == 1
    annotation = record.annotations[0]
    assert annotation["action"] == "allow"
    assert annotation["event"] == "answer_out"
    assert annotation["type"] == "oversight"


def test_oversight_manager_policy_bypass(tmp_path, monkeypatch):
    policy_file = tmp_path / "policy.yaml"
    policy_file.write_text(
        """
allow_patterns:
  - "^SAFE PAYLOAD$"
""",
        encoding="utf-8",
    )

    class SentinelService:
        def __init__(self, *args, **kwargs):
            self.called = False

        def scan(self, *args, **kwargs):
            self.called = True
            raise AssertionError("Scan should not occur for bypassed events")

    monkeypatch.setattr("torusflow.oversight.manager.OversightService", SentinelService)

    config = OversightConfig(enabled=True, model="stub:model", policy_path=str(policy_file))
    manager = OversightManager(config=config, conversation_repository=None)

    decision = manager.scan("SAFE PAYLOAD", event_type="tool_response", conversation_id=None)
    assert decision.action == "allow"
    assert decision.rationale == "Policy bypass."
    assert isinstance(manager._service, SentinelService)
    assert manager._service.called is False
