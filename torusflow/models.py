"""Core data models for TorusFlow ISOAN agents."""

from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Iterable, List, Mapping, MutableMapping, Optional

ISO8601 = "%Y-%m-%dT%H:%M:%S.%fZ"


def utcnow() -> str:
    """Return current time in ISO-8601 UTC format."""
    return datetime.now(timezone.utc).strftime(ISO8601)


@dataclass(slots=True)
class AgentMetadata:
    """Metadata advertised for an agent on the Torus network."""

    name: str
    description: str
    capabilities: List[str] = field(default_factory=list)
    endpoint: Optional[str] = None
    extra: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "name": self.name,
            "description": self.description,
            "capabilities": list(self.capabilities),
        }
        if self.endpoint is not None:
            payload["endpoint"] = self.endpoint
        if self.extra:
            payload["extra"] = dict(self.extra)
        return payload

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "AgentMetadata":
        capabilities = data.get("capabilities") or []
        extra = data.get("extra") or {}
        return cls(
            name=str(data.get("name")),
            description=str(data.get("description", "")),
            capabilities=list(capabilities),
            endpoint=data.get("endpoint"),
            extra=dict(extra),
        )


@dataclass(slots=True)
class SharedAgentState:
    """State shared between Runner and Optimizer."""

    agents: Dict[str, AgentMetadata] = field(default_factory=dict)
    accessible_agents: List[str] = field(default_factory=list)
    weights: Dict[str, float] = field(default_factory=dict)
    guidance: str = ""
    description: str = ""
    user_guidance: str = ""
    whitelist: List[str] = field(default_factory=list)
    blacklist: List[str] = field(default_factory=list)
    static_agent_list: bool = False
    updated_at: str = field(default_factory=utcnow)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "agents": {name: metadata.to_dict() for name, metadata in self.agents.items()},
            "accessible_agents": list(self.accessible_agents),
            "weights": dict(self.weights),
            "guidance": self.guidance,
            "description": self.description,
            "user_guidance": self.user_guidance,
            "whitelist": list(self.whitelist),
            "blacklist": list(self.blacklist),
            "static_agent_list": self.static_agent_list,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: Optional[Mapping[str, Any]]) -> "SharedAgentState":
        if not data:
            return cls()
        agents_payload = data.get("agents") or {}
        agents = {
            name: AgentMetadata.from_dict({"name": name, **details})
            for name, details in agents_payload.items()
        }
        return cls(
            agents=agents,
            accessible_agents=list(data.get("accessible_agents") or []),
            weights={str(k): float(v) for k, v in (data.get("weights") or {}).items()},
            guidance=str(data.get("guidance", "")),
            description=str(data.get("description", "")),
            user_guidance=str(data.get("user_guidance", "")),
            whitelist=list(data.get("whitelist") or []),
            blacklist=list(data.get("blacklist") or []),
            static_agent_list=bool(data.get("static_agent_list", False)),
            updated_at=str(data.get("updated_at", utcnow())),
        )

    def ensure_agent(self, metadata: AgentMetadata, weight: float = 1.0) -> None:
        self.agents[metadata.name] = metadata
        self.weights.setdefault(metadata.name, float(weight))
        if metadata.name not in self.accessible_agents:
            self.accessible_agents.append(metadata.name)
        self.updated_at = utcnow()

    def remove_agent(self, agent_name: str) -> None:
        self.agents.pop(agent_name, None)
        self.weights.pop(agent_name, None)
        if agent_name in self.accessible_agents:
            self.accessible_agents.remove(agent_name)
        self.updated_at = utcnow()


@dataclass(slots=True)
class FeedbackRecord:
    """Captures feedback exchanged between agents."""

    sender: str
    message: str
    created_at: str = field(default_factory=utcnow)
    response: Optional[str] = None
    resolved_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "sender": self.sender,
            "message": self.message,
            "created_at": self.created_at,
            "response": self.response,
            "resolved_at": self.resolved_at,
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "FeedbackRecord":
        return cls(
            sender=str(payload.get("sender", "")),
            message=str(payload.get("message", "")),
            created_at=str(payload.get("created_at", utcnow())),
            response=payload.get("response"),
            resolved_at=payload.get("resolved_at"),
        )


@dataclass(slots=True)
class ConversationRecord:
    """Persistent record for a query cycle."""

    conversation_id: str
    request: Dict[str, Any]
    created_at: str = field(default_factory=utcnow)
    updated_at: str = field(default_factory=utcnow)
    runner_trace: List[Dict[str, Any]] = field(default_factory=list)
    optimizer_actions: List[Dict[str, Any]] = field(default_factory=list)
    annotations: List[Dict[str, Any]] = field(default_factory=list)
    feedback: List[FeedbackRecord] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "conversation_id": self.conversation_id,
            "request": dict(self.request),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "runner_trace": list(self.runner_trace),
            "optimizer_actions": list(self.optimizer_actions),
            "feedback": [record.to_dict() for record in self.feedback],
            "annotations": list(self.annotations),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "ConversationRecord":
        feedback_payload = payload.get("feedback") or []
        return cls(
            conversation_id=str(payload.get("conversation_id")),
            request=dict(payload.get("request") or {}),
            created_at=str(payload.get("created_at", utcnow())),
            updated_at=str(payload.get("updated_at", utcnow())),
            runner_trace=list(payload.get("runner_trace") or []),
            optimizer_actions=list(payload.get("optimizer_actions") or []),
            feedback=[FeedbackRecord.from_dict(item) for item in feedback_payload],
            annotations=list(payload.get("annotations") or []),
        )

    def append_runner_trace(self, trace: List[Dict[str, Any]]) -> None:
        self.runner_trace.extend(trace)
        self.updated_at = utcnow()

    def append_optimizer_action(self, action: Mapping[str, Any]) -> None:
        self.optimizer_actions.append(dict(action))
        self.updated_at = utcnow()

    def add_feedback(self, record: FeedbackRecord) -> None:
        self.feedback.append(record)
        self.updated_at = utcnow()

    def add_annotation(self, note: Mapping[str, Any]) -> None:
        self.annotations.append(dict(note))
        self.updated_at = utcnow()


class SharedStateRepository:
    """In-memory stand-in for the persisted shared state store."""

    def __init__(self, *_args: Any, **_kwargs: Any) -> None:
        self._state = SharedAgentState()

    def load(self) -> SharedAgentState:
        # Return a defensive copy so callers cannot mutate internal state by reference.
        return SharedAgentState.from_dict(self._state.to_dict())

    def save(self, state: SharedAgentState) -> None:
        self._state = SharedAgentState.from_dict(state.to_dict())

    def has_state(self) -> bool:
        return bool(self._state.agents)


class ConversationRepository:
    """Simple in-memory repository for conversation records."""

    def __init__(self, *_args: Any, **_kwargs: Any) -> None:
        self._records: Dict[str, ConversationRecord] = {}

    def save(self, record: ConversationRecord) -> None:
        self._records[record.conversation_id] = ConversationRecord.from_dict(record.to_dict())

    def load(self, conversation_id: str) -> Optional[ConversationRecord]:
        record = self._records.get(conversation_id)
        if not record:
            return None
        return ConversationRecord.from_dict(record.to_dict())

    def upsert(self, conversation_id: str, mutate: Callable[[ConversationRecord], None]) -> ConversationRecord:
        record = self.load(conversation_id)
        if record is None:
            record = ConversationRecord(conversation_id=conversation_id, request={})
        mutate(record)
        self.save(record)
        return record

    def list_conversations(self) -> Iterable[str]:
        return list(self._records.keys())

    def append_feedback(self, conversation_id: str, feedback: FeedbackRecord) -> ConversationRecord:
        def _mutate(record: ConversationRecord) -> None:
            record.add_feedback(feedback)

        return self.upsert(conversation_id, _mutate)

    def find_conversations(self, query: str, *, limit: int = 5) -> List[Dict[str, Any]]:
        query_lower = query.lower()
        results: List[Dict[str, Any]] = []
        for conversation_id in sorted(self._records.keys(), reverse=True):
            record = self._records[conversation_id]
            payload = record.to_dict()
            if query_lower in json.dumps(payload).lower():
                results.append(
                    {
                        "conversation_id": conversation_id,
                        "created_at": payload.get("created_at"),
                        "updated_at": payload.get("updated_at"),
                        "request": payload.get("request"),
                    }
                )
            if len(results) >= limit:
                break
        return results

    def sample_conversations(self, count: int = 3) -> List[Dict[str, Any]]:
        if not self._records:
            return []
        conversation_ids = list(self._records.keys())
        chosen = random.sample(conversation_ids, k=min(count, len(conversation_ids)))
        return [self._records[cid].to_dict() for cid in chosen]

    def annotate_conversation(self, conversation_id: str, annotation: Dict[str, Any]) -> ConversationRecord:
        def _mutate(record: ConversationRecord) -> None:
            record.add_annotation(annotation)

        return self.upsert(conversation_id, _mutate)
