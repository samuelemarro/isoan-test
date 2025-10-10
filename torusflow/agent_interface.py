"""A2A integration layer exposing the ISOAN agent."""

from __future__ import annotations

import json
from contextlib import nullcontext
from typing import Any, Dict, Optional

from python_a2a import A2AServer, TaskState, TaskStatus

from torusflow.isoan_agent import ISOANAgent
from torusflow.telemetry import (
    configure_telemetry,
    extract_trace_context,
    get_tracer,
    record_event,
)


class TorusFlowA2AServer(A2AServer):
    """Bridges the ISOAN agent with the python-a2a protocol."""

    def __init__(self, *, agent: Optional[ISOANAgent] = None, **kwargs: Any) -> None:
        configure_telemetry()
        self._tracer = get_tracer("torusflow.a2a")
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
        task_type = metadata.get("type", "query")
        carrier = self._extract_trace_carrier(metadata)
        context = extract_trace_context(carrier)
        print('Extracted trace carrier:', carrier)
        print('Extracted trace context:', context)
        span_cm = (
            self._tracer.start_as_current_span("a2a.task", context=context)
            if self._tracer
            else nullcontext(None)
        )
        with span_cm as span:
            if span is not None:
                span.set_attribute("task.type", task_type)
                if getattr(task, "id", None):
                    span.set_attribute("task.id", str(getattr(task, "id")))

            record_event(
                "a2a.task.received",
                {
                    "task_id": getattr(task, "id", "unknown"),
                    "task_type": task_type,
                },
            )

            if task_type == "feedback":
                conversation_id = metadata.get("conversation_id")
                sender = metadata.get("sender", "unknown")
                message = self._extract_text(task.message)
                if not conversation_id:
                    raise ValueError("Feedback tasks require a conversation_id in metadata")
                reply = self._isoan.feedback(conversation_id, sender, message)
                task.status = TaskStatus(state=TaskState.COMPLETED)
                task.metadata["conversation_id"] = conversation_id
                self._apply_oversight(task, reply.oversight, default_action="feedback_out")
                task.artifacts = [
                    {
                        "parts": [
                            {"type": "text", "text": reply.reply or ""},
                            {
                                "type": "text",
                                "text": f"conversation_id={conversation_id}",
                            },
                        ]
                    }
                ]
                record_event(
                    "a2a.feedback.completed",
                    {"conversation_id": conversation_id, "task_id": getattr(task, "id", "unknown")},
                )
                return task

            # Default to query flow
            user_query = self._extract_text(task.message)
            response = self._isoan.query(user_query, conversation_id=metadata.get("conversation_id"))
            task.status = TaskStatus(state=TaskState.COMPLETED)
            task.metadata["conversation_id"] = response.conversation_id
            task.metadata["runner_trace_size"] = len(response.runner_trace)
            task.metadata["optimizer_trace_size"] = len(response.optimizer_trace)
            self._apply_oversight(task, response.oversight, default_action="answer_out")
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
            record_event(
                "a2a.query.completed",
                {
                    "conversation_id": response.conversation_id,
                    "task_id": getattr(task, "id", "unknown"),
                    "answer_size": len(response.answer),
                },
            )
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

    @staticmethod
    def _extract_trace_carrier(metadata: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        telemetry_block = metadata.get("telemetry")
        if isinstance(telemetry_block, dict) and telemetry_block:
            return telemetry_block
        carrier = {}
        for key in ("traceparent", "tracestate"):
            value = metadata.get(key)
            if isinstance(value, str) and value:
                carrier[key] = value
        return carrier or None

    def _apply_oversight(
        self,
        task,
        oversight: Optional[Dict[str, Any]],
        *,
        default_action: str,
    ) -> None:
        if not oversight:
            return
        task.metadata["oversight"] = oversight
        action_payload = oversight.get(default_action) or {}
        if not action_payload:
            for candidate in oversight.values():
                if isinstance(candidate, dict) and candidate.get("action"):
                    action_payload = candidate
                    break
        action = str(action_payload.get("action", "")).lower()
        if action == "block":
            task.status = TaskStatus(state=TaskState.FAILED)
