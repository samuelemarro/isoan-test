"""High-level orchestration for running oversight checks."""

from __future__ import annotations

import hashlib
import logging
import os
from typing import Dict, Optional

from torusflow.config import OversightConfig
from torusflow.storage import ConversationRepository
from torusflow.telemetry import record_event

from .policy import OversightPolicy, OversightPolicyConfig
from .schema import ALLOW, BLOCK, OversightContext, OversightDecision
from .service import OversightService

LOGGER = logging.getLogger("torusflow.oversight.manager")

DEFAULT_ENABLED_EVENTS = {
    "inbound_query",
    "tool_response",
    "feedback_in",
    "answer_out",
    "feedback_out",
}


class OversightManager:
    """Coordinates policy checks, model calls, caching, and logging."""

    def __init__(
        self,
        *,
        config: OversightConfig,
        conversation_repository: Optional[ConversationRepository] = None,
    ) -> None:
        self._config = config
        self._conversation_repo = conversation_repository
        env_disabled = os.getenv("TORUSFLOW_OVERSIGHT_DISABLED", "").strip()
        self._enabled = bool(config.enabled) and env_disabled not in {"1", "true", "yes"}

        enabled_events = set(config.enabled_events or []) or set(DEFAULT_ENABLED_EVENTS)
        policy_config = OversightPolicyConfig(enabled_events=set(k.lower() for k in enabled_events))
        self._policy = OversightPolicy(
            config=policy_config,
            policy_path=config.policy_path,
            enabled_events=enabled_events,
        )
        self._service = OversightService(
            model=config.model,
            temperature=config.temperature,
            timeout_ms=config.timeout_ms,
            model_kwargs=config.kwargs,
        ) if self._enabled else None

        self._cache: Dict[str, OversightDecision] = {}

    @property
    def enabled(self) -> bool:
        return self._enabled and self._service is not None

    def scan(
        self,
        text: str,
        *,
        event_type: str,
        conversation_id: Optional[str] = None,
        source: Optional[str] = None,
        metadata: Optional[Dict[str, object]] = None,
    ) -> OversightDecision:
        if not self.enabled:
            return OversightDecision(action=ALLOW)

        sanitized_text = text or ""
        context = OversightContext(
            event_type=event_type,
            conversation_id=conversation_id,
            source=source,
            metadata=dict(metadata or {}),
        )
        context.text_hash = self._hash_text(sanitized_text)

        if not self._policy.should_check(sanitized_text, context):
            decision = OversightDecision(action=ALLOW, confidence=1.0, rationale="Policy bypass.")
            self._emit_telemetry(decision, context)
            return decision

        cache_key = self._cache_key(context.event_type, context.text_hash)
        if cache_key in self._cache:
            cached = self._cache[cache_key]
            self._emit_telemetry(cached, context, cached=True)
            return cached

        try:
            decision = self._service.scan(sanitized_text, context)  # type: ignore[union-attr]
        except Exception as exc:  # pragma: no cover - runtime safety net
            LOGGER.error("Oversight scan failed for event '%s': %s", event_type, exc)
            decision = OversightDecision(
                action="review",
                rationale=f"Oversight service failure: {exc}",
                confidence=0.0,
            )

        decision = self._policy.apply(decision)
        self._cache[cache_key] = decision
        self._record_annotation(decision, context)
        self._emit_telemetry(decision, context)
        return decision

    def _record_annotation(self, decision: OversightDecision, context: OversightContext) -> None:
        if not self._conversation_repo or not context.conversation_id:
            return
        annotation = {
            "type": "oversight",
            "event": context.event_type,
            "action": decision.normalized_action(),
            "categories": list(decision.categories),
            "confidence": decision.confidence,
            "rationale": decision.rationale,
            "text_hash": context.text_hash,
        }
        try:
            self._conversation_repo.upsert(
                context.conversation_id,
                lambda record: record.add_annotation(annotation),
            )
        except Exception as exc:  # pragma: no cover - storage safety net
            LOGGER.warning(
                "Failed to persist oversight annotation for conversation '%s': %s",
                context.conversation_id,
                exc,
            )

    def _emit_telemetry(
        self,
        decision: OversightDecision,
        context: OversightContext,
        cached: bool = False,
    ) -> None:
        record_event(
            "oversight.decision",
            {
                "event": context.event_type,
                "conversation_id": context.conversation_id or "",
                "action": decision.normalized_action(),
                "categories": ",".join(decision.categories),
                "confidence": decision.confidence,
                "cached": cached,
            },
        )

    @staticmethod
    def _hash_text(text: str) -> str:
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        return digest[:32]

    @staticmethod
    def _cache_key(event_type: str, text_hash: Optional[str]) -> str:
        return f"{event_type}:{text_hash}"


def build_oversight_manager(
    config: OversightConfig,
    conversation_repository: Optional[ConversationRepository] = None,
) -> OversightManager:
    """Factory that hides disabled state handling and defaults."""

    manager = OversightManager(
        config=config,
        conversation_repository=conversation_repository,
    )
    if not manager.enabled:
        LOGGER.info(
            "Oversight disabled (config.enabled=%s, env=%s)",
            config.enabled,
            os.getenv("TORUSFLOW_OVERSIGHT_DISABLED"),
        )
    return manager
