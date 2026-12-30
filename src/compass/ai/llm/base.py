"""What differs between the model providers. The calls themselves are the same OpenAI-compatible
protocol for all of them and stay in `compass.ai`."""

from abc import ABC, abstractmethod


class Provider(ABC):
    @abstractmethod
    def missing(self, s: dict[str, object]) -> list[str]:
        """Required values that are not set, apart from the model."""

    @abstractmethod
    def base_url(self, s: dict[str, object]) -> str: ...

    @abstractmethod
    def headers(self) -> dict[str, str]:
        """Authorization headers of this provider."""

    @abstractmethod
    def leaves_machine(self, s: dict[str, object], models: list[str]) -> bool:
        """True when note text is sent off this machine."""

    def chat_options(self, s: dict[str, object]) -> dict[str, object]:
        """Extra fields of a chat request."""
        return {}

    def timeout(self, s: dict[str, object], seconds: int) -> int:
        """How long to wait for a chat answer, when a feature would wait `seconds`."""
        return seconds
