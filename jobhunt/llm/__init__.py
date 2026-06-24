from jobhunt.config import Config

from .base import LLMProvider, Message
from .claude import ClaudeProvider
from .ollama import OllamaProvider
from .openai_provider import OpenAIProvider


def get_provider(config: Config) -> LLMProvider:
    provider = config.get("llm.provider")
    api_key = config.get("llm.api_key") or ""

    if provider == "claude":
        if not api_key:
            raise ValueError("Claude API key not configured")
        base_url = config.get("llm.claude_url")
        return ClaudeProvider(api_key=api_key, base_url=base_url)
    elif provider == "openai":
        if not api_key:
            raise ValueError("OpenAI API key not configured")
        base_url = config.get("llm.openai_url")
        return OpenAIProvider(api_key=api_key, base_url=base_url)
    elif provider == "ollama":
        base_url = config.get("llm.ollama_url") or "http://localhost:11434"
        return OllamaProvider(base_url=base_url)
    else:
        raise ValueError(f"Unknown LLM provider: {provider}")


__all__ = ["LLMProvider", "Message", "get_provider"]
