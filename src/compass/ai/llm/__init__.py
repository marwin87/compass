"""The model providers; the `ai_connection` setting picks one."""

from compass.ai.llm.base import Provider
from compass.ai.llm.local import Local
from compass.ai.llm.openrouter import OpenRouter

_PROVIDERS: dict[str, Provider] = {"openrouter": OpenRouter(), "local": Local()}


def provider(s: dict[str, object]) -> Provider:
    return _PROVIDERS[str(s["ai_connection"])]
