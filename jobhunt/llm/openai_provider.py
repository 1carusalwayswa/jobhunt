from collections.abc import AsyncIterator

import openai

from .base import LLMProvider, Message

DEFAULT_MODEL = "gpt-4o"


class OpenAIProvider(LLMProvider):
    def __init__(self, api_key: str, base_url: str | None = None):
        kwargs = {"api_key": api_key}
        if base_url:
            kwargs["base_url"] = base_url + "/v1"
        self._client = openai.OpenAI(**kwargs)

    async def complete(
        self, messages: list[Message], model: str | None = None
    ) -> str:
        chat = [{"role": m.role, "content": m.content} for m in messages]
        resp = self._client.chat.completions.create(
            model=model or DEFAULT_MODEL, messages=chat
        )
        return resp.choices[0].message.content

    async def stream(
        self, messages: list[Message], model: str | None = None
    ) -> AsyncIterator[str]:
        chat = [{"role": m.role, "content": m.content} for m in messages]
        stream = self._client.chat.completions.create(
            model=model or DEFAULT_MODEL, messages=chat, stream=True
        )
        for chunk in stream:
            if chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content
