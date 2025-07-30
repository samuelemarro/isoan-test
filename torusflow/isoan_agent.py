"""Lightweight ISOAN agent used before the Runner/Optimizer stack."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from torusflow import fake_torus


@dataclass
class QueryResponse:
    """Minimal response for a user query."""

    conversation_id: str
    answer: str
    agents_consulted: List[str] = field(default_factory=list)


@dataclass
class FeedbackResponse:
    """Acknowledgement returned after recording feedback."""

    conversation_id: str
    reply: str


DEFAULT_AGENT_NAME = "TorusFlow ISOAN"
DEFAULT_AGENT_DESCRIPTION = "Simplified ISOAN stub that fans queries to local agents."
DEFAULT_AGENT_VERSION = "0.1.0"


class ISOANAgent:
    """Earlier ISOAN implementation that fans queries to the fake Torus network."""

    def __init__(self, *, accessible_agents: Optional[List[str]] = None) -> None:
        self._accessible_agents = list(accessible_agents or self._default_agents())
        self._conversations: Dict[str, Dict[str, List[str]]] = {}
        self._agent_name = DEFAULT_AGENT_NAME
        self._agent_description = DEFAULT_AGENT_DESCRIPTION
        self._agent_version = DEFAULT_AGENT_VERSION

    def query(
        self,
        user_query: str,
        *,
        conversation_id: Optional[str] = None,
    ) -> QueryResponse:
        conversation_id = conversation_id or str(uuid.uuid4())
        record = self._conversations.setdefault(
            conversation_id,
            {"queries": [], "feedback": []},
        )
        record["queries"].append(user_query)

        answers: List[str] = []
        consulted: List[str] = []
        for agent_name in self._accessible_agents:
            try:
                payload, metadata = fake_torus.invoke_agent(agent_name, {"message": user_query})
            except KeyError:
                answers.append(f"{agent_name}: unavailable")
                continue
            consulted.append(agent_name)
            formatted_payload = self._format_payload(payload)
            answers.append(f"{agent_name}: {formatted_payload}")
            weight = metadata.get("weight") if isinstance(metadata, dict) else None
            if weight is not None:
                answers[-1] += f" (weight={weight})"
        if not answers:
            answers.append("No Torus agents available.")

        combined_answer = "\n".join(answers)
        return QueryResponse(
            conversation_id=conversation_id,
            answer=combined_answer,
            agents_consulted=consulted,
        )

    def feedback(self, conversation_id: str, sender: str, message: str) -> FeedbackResponse:
        record = self._conversations.setdefault(
            conversation_id,
            {"queries": [], "feedback": []},
        )
        entry = f"{sender}: {message}" if sender else message
        record["feedback"].append(entry)
        if self._accessible_agents:
            fake_torus.record_feedback(self._accessible_agents[0], message, source=sender or "unknown")
        return FeedbackResponse(conversation_id=conversation_id, reply="Feedback recorded.")

    def conversation_record(self, conversation_id: str) -> Optional[Dict[str, List[str]]]:
        record = self._conversations.get(conversation_id)
        if not record:
            return None
        return {
            "conversation_id": conversation_id,
            "queries": list(record["queries"]),
            "feedback": list(record["feedback"]),
        }

    def a2a_metadata(self) -> Dict[str, str]:
        return {
            "name": self._agent_name,
            "description": self._agent_description,
            "version": self._agent_version,
        }

    def set_agent_identity(self, *, name: Optional[str] = None, description: Optional[str] = None, version: Optional[str] = None) -> None:
        if name:
            self._agent_name = name
        if description:
            self._agent_description = description
        if version:
            self._agent_version = version

    def set_accessible_agents(self, agents: List[str]) -> None:
        self._accessible_agents = list(agents)

    def _format_payload(self, payload) -> str:
        if isinstance(payload, (dict, list)):
            return json.dumps(payload, sort_keys=True)
        return str(payload)

    def _default_agents(self) -> List[str]:
        catalogue = fake_torus.list_agents()
        if not catalogue:
            return []
        return list(catalogue.keys())


__all__ = [
    "ISOANAgent",
    "QueryResponse",
    "FeedbackResponse",
]
