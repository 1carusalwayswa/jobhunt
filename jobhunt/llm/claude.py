from collections.abc import AsyncIterator

import anthropic

from .base import LLMProvider, Message

DEFAULT_MODEL = "claude-sonnet-4-6"


class ClaudeProvider(LLMProvider):
    def __init__(self, api_key: str, base_url: str | None = None):
        kwargs = {"api_key": api_key}
        if base_url:
            kwargs["base_url"] = base_url
        self._client = anthropic.Anthropic(**kwargs)
        self._async_client = anthropic.AsyncAnthropic(**kwargs)

    async def complete(
        self, messages: list[Message], model: str | None = None
    ) -> str:
        system = None
        chat = []
        for m in messages:
            if m.role == "system":
                system = m.content
            else:
                chat.append({"role": m.role, "content": m.content})

        kwargs = {"model": model or DEFAULT_MODEL, "max_tokens": 4096, "messages": chat}
        if system:
            kwargs["system"] = system

        resp = self._client.messages.create(**kwargs)
        return resp.content[0].text

    async def stream(
        self, messages: list[Message], model: str | None = None
    ) -> AsyncIterator[str]:
        system = None
        chat = []
        for m in messages:
            if m.role == "system":
                system = m.content
            else:
                chat.append({"role": m.role, "content": m.content})

        kwargs = {"model": model or DEFAULT_MODEL, "max_tokens": 4096, "messages": chat}
        if system:
            kwargs["system"] = system

        # the sync client would block the event loop between chunks, making
        # StreamingResponse buffer the whole reply into one burst
        async with self._async_client.messages.stream(**kwargs) as stream:
            async for text in stream.text_stream:
                yield text
