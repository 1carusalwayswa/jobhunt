from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass


@dataclass
class Message:
    role: str
    content: str


class LLMProvider(ABC):
    @abstractmethod
    async def complete(
        self, messages: list[Message], model: str | None = None
    ) -> str: ...

    @abstractmethod
    async def stream(
        self, messages: list[Message], model: str | None = None
    ) -> AsyncIterator[str]: ...

    async def test_connection(self) -> bool:
        try:
            await self.complete([Message(role="user", content="Say OK")])
            return True
        except Exception:
            return False
