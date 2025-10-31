"""LLM helpers for Runner and Optimizer mini-agents."""

from __future__ import annotations

from typing import Mapping, Optional

from langchain.chat_models import init_chat_model
from langchain_core.language_models.chat_models import BaseChatModel


def build_chat_model(
    default_model: str,
    *,
    settings: Optional[Mapping[str, object]] = None,
) -> BaseChatModel:
    model_name = settings.get("model") if settings and settings.get("model") else default_model
    model_kwargs = dict(settings.get("kwargs", {})) if settings else {}
    if settings and settings.get("temperature") is not None:
        model_kwargs.setdefault("temperature", settings["temperature"])
    try:
        return init_chat_model(model_name, **model_kwargs)
    except Exception as exc:  # pragma: no cover - surface configuration issues clearly
        raise RuntimeError(f"Failed to initialise chat model '{model_name}': {exc}. Note: if you are installing packages, make sure you install them with `uv pip install`, rather than `pip install`")


def get_runner_model(*, model_config: Optional[Mapping[str, object]] = None) -> BaseChatModel:
    return build_chat_model("openai:gpt-4o-mini", settings=model_config)


def get_optimizer_model(*, model_config: Optional[Mapping[str, object]] = None) -> BaseChatModel:
    return build_chat_model("openai:gpt-4o-mini", settings=model_config)
