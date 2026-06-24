from collections.abc import AsyncIterator

import httpx

from .base import LLMProvider, Message

DEFAULT_MODEL = "llama3.1"
DEFAULT_BASE_URL = "http://localhost:11434"


class OllamaProvider(LLMProvider):
    def __init__(self, base_url: str = DEFAULT_BASE_URL):
        self._base_url = base_url.rstrip("/")

    async def complete(
        self, messages: list[Message], model: str | None = None
    ) -> str:
        chat = [{"role": m.role, "content": m.content} for m in messages]
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"{self._base_url}/api/chat",
                json={"model": model or DEFAULT_MODEL, "messages": chat, "stream": False},
                timeout=120,
            )
            resp.raise_for_status()
            return resp.json()["message"]["content"]

    async def stream(
        self, messages: list[Message], model: str | None = None
    ) -> AsyncIterator[str]:
        import json as json_mod

        chat = [{"role": m.role, "content": m.content} for m in messages]
        async with httpx.AsyncClient() as client:
            async with client.stream(
                "POST",
                f"{self._base_url}/api/chat",
                json={"model": model or DEFAULT_MODEL, "messages": chat, "stream": True},
                timeout=120,
            ) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if line:
                        data = json_mod.loads(line)
                        if content := data.get("message", {}).get("content"):
                            yield content
