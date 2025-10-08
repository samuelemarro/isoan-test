"""Data structures shared across the oversight components."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

OversightAction = str  # alias for clarity

ALLOW: OversightAction = "allow"
REVIEW: OversightAction = "review"
BLOCK: OversightAction = "block"
VALID_ACTIONS = {ALLOW, REVIEW, BLOCK}


@dataclass(slots=True)
class OversightContext:
    """Context describing the text that requires oversight."""

    event_type: str
    conversation_id: Optional[str] = None
    source: Optional[str] = None
    user_id: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    text_hash: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "event_type": self.event_type,
        }
        if self.conversation_id:
            payload["conversation_id"] = self.conversation_id
        if self.source:
            payload["source"] = self.source
        if self.user_id:
            payload["user_id"] = self.user_id
        if self.metadata:
            payload["metadata"] = dict(self.metadata)
        if self.text_hash:
            payload["text_hash"] = self.text_hash
        return payload


@dataclass(slots=True)
class OversightDecision:
    """Outcome returned by the oversight LLM."""

    action: OversightAction = ALLOW
    categories: List[str] = field(default_factory=list)
    confidence: float = 0.0
    rationale: str = ""
    raw: Dict[str, Any] = field(default_factory=dict)

    def normalized_action(self) -> OversightAction:
        action = (self.action or ALLOW).lower()
        if action not in VALID_ACTIONS:
            return REVIEW
        return action

    def is_block(self) -> bool:
        return self.normalized_action() == BLOCK

    def is_review(self) -> bool:
        return self.normalized_action() == REVIEW

    def merge_categories(self, extra: Sequence[str]) -> None:
        existing = set(self.categories)
        for item in extra:
            if item not in existing:
                self.categories.append(item)
                existing.add(item)
