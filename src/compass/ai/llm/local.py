"""A local OpenAI-compatible server: Ollama, LM Studio, llama.cpp."""

from urllib.parse import urlparse

from compass.ai.llm.base import Provider

# host.docker.internal: the computer itself, as seen from the app's container
THIS_MACHINE = {"localhost", "127.0.0.1", "::1", "host.docker.internal"}
# Ollama forwards these models to its own servers, even when called on localhost
OLLAMA_CLOUD = ("-cloud", ":cloud")


def _address(s: dict[str, object]) -> str:
    address = str(s["ai_address"]).strip().rstrip("/")
    return address if not address or "//" in address else f"http://{address}"


class Local(Provider):
    def missing(self, s: dict[str, object]) -> list[str]:
        return [] if _address(s) else ["address"]

    def base_url(self, s: dict[str, object]) -> str:
        return _address(s)

    def headers(self) -> dict[str, str]:
        return {}  # the OpenRouter key must never reach a local address

    def leaves_machine(self, s: dict[str, object], models: list[str]) -> bool:
        host = urlparse(_address(s)).hostname or ""
        return host not in THIS_MACHINE or any(m.endswith(OLLAMA_CLOUD) for m in models)
