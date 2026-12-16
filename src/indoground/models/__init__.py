"""Chat model adapters. `build_model` turns a system config into a ChatModel."""

from __future__ import annotations

from indoground.config import SystemConfig
from indoground.models.base import ChatModel, ChatResult, ModelError
from indoground.schema import Item

__all__ = ["ChatModel", "ChatResult", "ModelError", "build_model"]


def build_model(config: SystemConfig, items: list[Item] | None = None) -> ChatModel:
    """The mock needs the items it answers; the other adapters ignore them."""
    if config.adapter == "mock":
        from indoground.models.mock import MockModel

        return MockModel(config.system_id, items or [])
    if config.adapter == "ollama":
        from indoground.models.ollama import OllamaModel

        assert config.base_url is not None
        return OllamaModel(config.system_id, config.base_url, config.model, config.context_tokens)
    if config.adapter == "openai_compat":
        from indoground.models.openai_compat import OpenAICompatModel

        assert config.base_url is not None
        return OpenAICompatModel(
            config.system_id, config.base_url, config.model, api_key_env=config.api_key_env
        )
    if config.adapter == "anthropic":
        from indoground.models.anthropic import AnthropicModel

        return AnthropicModel(config.system_id, config.model)
    raise ValueError(f"unknown adapter {config.adapter!r}")
