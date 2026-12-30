"""Cloud models through OpenRouter."""

from compass import config
from compass.ai.llm.base import Provider

URL = "https://openrouter.ai/api/v1"


class OpenRouter(Provider):
    def missing(self, s: dict[str, object]) -> list[str]:
        return [] if config.ai_key() else ["key"]

    def base_url(self, s: dict[str, object]) -> str:
        return URL

    def headers(self) -> dict[str, str]:
        key = config.ai_key()
        return {"Authorization": f"Bearer {key}"} if key else {}

    def leaves_machine(self, s: dict[str, object], models: list[str]) -> bool:
        return True
