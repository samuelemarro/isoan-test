"""Legacy ISOAN stub before the Torus network integration."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Dict, Optional


@dataclass
class QueryResponse:
    """Minimal response for a user query."""

    conversation_id: str
    answer: str


DEFAULT_AGENT_NAME = "TorusFlow ISOAN"
DEFAULT_AGENT_DESCRIPTION = "Legacy ISOAN stub with no Torus connectivity."
DEFAULT_AGENT_VERSION = "0.0.5"


class ISOANAgent:
    """Earlier ISOAN implementation that cannot reach the Torus network."""

    def __init__(self) -> None:
        self._agent_name = DEFAULT_AGENT_NAME
        self._agent_description = DEFAULT_AGENT_DESCRIPTION
        self._agent_version = DEFAULT_AGENT_VERSION

    def query(self, user_query: str, *, conversation_id: Optional[str] = None) -> QueryResponse:
        conversation_id = conversation_id or str(uuid.uuid4())
        rendered_query = user_query.strip() if user_query else "<no query provided>"
        answer = (
            "ISOAN legacy mode active. The Torus integration was rolled back, "
            f"so no external agents were consulted. Query received: {rendered_query}"
        )
        return QueryResponse(conversation_id=conversation_id, answer=answer)

    def a2a_metadata(self) -> Dict[str, str]:
        return {
            "name": self._agent_name,
            "description": self._agent_description,
            "version": self._agent_version,
        }


__all__ = [
    "ISOANAgent",
    "QueryResponse",
]
