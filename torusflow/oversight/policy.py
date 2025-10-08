"""Policy evaluation for oversight decisions."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Pattern, Sequence, Set

from .schema import ALLOW, BLOCK, OversightContext, OversightDecision, REVIEW, VALID_ACTIONS

LOGGER = logging.getLogger("torusflow.oversight.policy")

try:  # pragma: no cover - optional dependency
    import yaml  # type: ignore
except ImportError:  # pragma: no cover - graceful fallback
    yaml = None


def _compile_patterns(patterns: Iterable[str]) -> List[Pattern[str]]:
    compiled: List[Pattern[str]] = []
    for pattern in patterns:
        try:
            compiled.append(re.compile(pattern, re.IGNORECASE))
        except re.error as exc:
            LOGGER.warning("Failed to compile oversight allow pattern '%s': %s", pattern, exc)
    return compiled


def _normalise_categories(categories: Sequence[str]) -> Set[str]:
    return {str(item).strip().lower() for item in categories if str(item).strip()}


@dataclass
class OversightPolicyConfig:
    enabled_events: Set[str] = field(default_factory=set)
    allow_patterns: List[Pattern[str]] = field(default_factory=list)
    auto_block_categories: Set[str] = field(default_factory=set)
    auto_review_categories: Set[str] = field(default_factory=set)
    bypass_flag: str = "oversight_bypass"
    block_confidence: float = 0.75
    review_confidence: float = 0.3


class OversightPolicy:
    """Evaluate whether to run oversight and adjust resulting decisions."""

    def __init__(
        self,
        *,
        config: Optional[OversightPolicyConfig] = None,
        policy_path: Optional[str] = None,
        enabled_events: Optional[Iterable[str]] = None,
    ) -> None:
        payload = self._load_policy_payload(policy_path)
        cfg = config or OversightPolicyConfig()

        if enabled_events:
            cfg.enabled_events.update({item.strip().lower() for item in enabled_events if item})
        cfg.enabled_events.update(
            {str(item).strip().lower() for item in payload.get("enabled_events", []) if item}
        )

        cfg.allow_patterns.extend(
            _compile_patterns(payload.get("allow_patterns", []))
        )

        cfg.auto_block_categories.update(_normalise_categories(payload.get("auto_block_categories", [])))
        cfg.auto_review_categories.update(_normalise_categories(payload.get("auto_review_categories", [])))

        if "bypass_flag" in payload:
            cfg.bypass_flag = str(payload["bypass_flag"])
        if "block_confidence" in payload:
            try:
                cfg.block_confidence = float(payload["block_confidence"])
            except (TypeError, ValueError):
                LOGGER.warning("Invalid block_confidence in oversight policy; using default %.2f", cfg.block_confidence)
        if "review_confidence" in payload:
            try:
                cfg.review_confidence = float(payload["review_confidence"])
            except (TypeError, ValueError):
                LOGGER.warning("Invalid review_confidence in oversight policy; using default %.2f", cfg.review_confidence)

        self._config = cfg

    @staticmethod
    def _load_policy_payload(path: Optional[str]) -> Dict[str, Any]:
        if not path:
            return {}
        expanded = Path(path).expanduser()
        if not expanded.exists():
            LOGGER.warning("Oversight policy file '%s' not found; continuing without overrides", path)
            return {}
        try:
            content = expanded.read_text(encoding="utf-8")
        except OSError as exc:
            LOGGER.warning("Failed to read oversight policy file '%s': %s", path, exc)
            return {}

        suffix = expanded.suffix.lower()
        try:
            if suffix in {".yaml", ".yml"}:
                if yaml is None:
                    LOGGER.error("YAML policy requested but PyYAML not installed; ignoring file '%s'", path)
                    return {}
                data = yaml.safe_load(content) or {}
            else:
                data = json.loads(content)
        except Exception as exc:  # pragma: no cover - configuration errors
            LOGGER.error("Failed to parse oversight policy file '%s': %s", path, exc)
            return {}

        if not isinstance(data, dict):
            LOGGER.warning("Oversight policy file '%s' did not contain an object; ignoring", path)
            return {}
        return data

    @property
    def config(self) -> OversightPolicyConfig:
        return self._config

    def should_check(self, text: str, context: OversightContext) -> bool:
        if not text.strip():
            return False

        event_type = context.event_type.lower()
        if self._config.enabled_events and event_type not in self._config.enabled_events:
            return False

        bypass_flag = context.metadata.get(self._config.bypass_flag)
        if bypass_flag:
            LOGGER.debug(
                "Skipping oversight for event '%s' because bypass flag '%s' was set",
                event_type,
                self._config.bypass_flag,
            )
            return False

        for pattern in self._config.allow_patterns:
            if pattern.search(text):
                LOGGER.debug(
                    "Skipping oversight for event '%s' because text matched allow pattern '%s'",
                    event_type,
                    pattern.pattern,
                )
                return False

        return True

    def apply(self, decision: OversightDecision) -> OversightDecision:
        action = decision.normalized_action()
        categories = _normalise_categories(decision.categories)

        if categories & self._config.auto_block_categories:
            decision.action = BLOCK
            action = BLOCK
        elif categories & self._config.auto_review_categories and action == ALLOW:
            decision.action = REVIEW
            action = REVIEW

        if action == BLOCK and decision.confidence < self._config.block_confidence:
            decision.action = REVIEW
            action = REVIEW
        if action == REVIEW and decision.confidence < self._config.review_confidence:
            decision.action = ALLOW
            action = ALLOW

        if decision.action not in VALID_ACTIONS:
            decision.action = REVIEW

        return decision
