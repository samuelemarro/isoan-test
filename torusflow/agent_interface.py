"""A2A integration layer exposing the ISOAN agent."""

from __future__ import annotations

import json
from typing import Any, Dict, Optional

from python_a2a import A2AServer, TaskState, TaskStatus

from torusflow.isoan_agent import ISOANAgent


class TorusFlowA2AServer(A2AServer):
    """Bridges the ISOAN agent with the python-a2a protocol."""

    def __init__(self, *, agent: Optional[ISOANAgent] = None, **kwargs: Any) -> None:
        self._isoan = agent or ISOANAgent()
        metadata = self._isoan.a2a_metadata()
        super().__init__(
            name=metadata.get("name"),
            description=metadata.get("description"),
            version=metadata.get("version"),
            **kwargs,
        )

    # Entry points ---------------------------------------------------------
    def handle_task(self, task):  # type: ignore[override]
        metadata = task.metadata or {}
        if task.metadata is None:
            task.metadata = metadata
        task_type = metadata.get("type", "query")
        if task_type == "feedback":
            conversation_id = metadata.get("conversation_id")
            sender = metadata.get("sender", "unknown")
            message = self._extract_text(task.message)
            if not conversation_id:
                raise ValueError("Feedback tasks require a conversation_id in metadata")
            reply = self._isoan.feedback(conversation_id, sender, message)
            task.status = TaskStatus(state=TaskState.COMPLETED)
            task.metadata["conversation_id"] = conversation_id
            metadata["conversation_id"] = conversation_id
            task.artifacts = [
                {
                    "parts": [
                        {"type": "text", "text": reply.reply},
                        {
                            "type": "text",
                            "text": f"conversation_id={conversation_id}",
                        },
                    ]
                }
            ]
            return task

        # Default to query flow
        user_query = self._extract_text(task.message)
        response = self._isoan.query(user_query, conversation_id=metadata.get("conversation_id"))
        task.status = TaskStatus(state=TaskState.COMPLETED)
        task.metadata["conversation_id"] = response.conversation_id
        task.metadata["agents_consulted"] = response.agents_consulted
        metadata["conversation_id"] = response.conversation_id
        metadata["agents_consulted"] = response.agents_consulted
        task.artifacts = [
            {
                "parts": [
                    {"type": "text", "text": response.answer},
                    {
                        "type": "text",
                        "text": f"conversation_id={response.conversation_id}",
                    },
                ]
            }
        ]
        return task

    # Helpers --------------------------------------------------------------
    def _extract_text(self, message: Optional[Dict[str, Any]]) -> str:
        if not message:
            return ""
        if isinstance(message, dict):
            if "parts" in message:
                for part in message["parts"]:
                    if isinstance(part, dict) and part.get("type") == "text":
                        return str(part.get("text", ""))
            content = message.get("content")
            if isinstance(content, dict):
                if "text" in content:
                    return str(content.get("text", ""))
                if "message" in content:
                    return str(content.get("message", ""))
            if "text" in message:
                return str(message.get("text", ""))
        return str(message)

    def conversation_history(self, conversation_id: str) -> str:
        record = self._isoan.conversation_record(conversation_id)
        if not record:
            return json.dumps({"conversation_id": conversation_id, "status": "missing"}, indent=2)
        return json.dumps(record, indent=2)
