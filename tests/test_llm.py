import pytest

from jobhunt.llm.base import LLMProvider, Message
from jobhunt.llm import get_provider
from jobhunt.config import Config
from tests.mock_llm_server import run_mock_server, MOCK_REPLY


@pytest.fixture(scope="module")
def mock_server():
    with run_mock_server() as url:
        yield url


def test_message_dataclass():
    msg = Message(role="user", content="hello")
    assert msg.role == "user"
    assert msg.content == "hello"


def test_get_provider_claude(tmp_path):
    cfg = Config(data_dir=tmp_path)
    cfg.set("llm.provider", "claude")
    cfg.set("llm.api_key", "sk-ant-test")
    provider = get_provider(cfg)
    assert isinstance(provider, LLMProvider)


def test_get_provider_openai(tmp_path):
    cfg = Config(data_dir=tmp_path)
    cfg.set("llm.provider", "openai")
    cfg.set("llm.api_key", "sk-test")
    provider = get_provider(cfg)
    assert isinstance(provider, LLMProvider)


def test_get_provider_ollama(tmp_path):
    cfg = Config(data_dir=tmp_path)
    cfg.set("llm.provider", "ollama")
    provider = get_provider(cfg)
    assert isinstance(provider, LLMProvider)


def test_get_provider_unknown(tmp_path):
    cfg = Config(data_dir=tmp_path)
    cfg.set("llm.provider", "unknown")
    with pytest.raises(ValueError, match="Unknown LLM provider"):
        get_provider(cfg)


@pytest.mark.asyncio
async def test_claude_complete(tmp_path, mock_server):
    cfg = Config(data_dir=tmp_path)
    cfg.set("llm.provider", "claude")
    cfg.set("llm.api_key", "sk-ant-test")
    cfg.set("llm.claude_url", mock_server)
    provider = get_provider(cfg)
    result = await provider.complete([Message(role="user", content="hi")])
    assert result == MOCK_REPLY


@pytest.mark.asyncio
async def test_openai_complete(tmp_path, mock_server):
    cfg = Config(data_dir=tmp_path)
    cfg.set("llm.provider", "openai")
    cfg.set("llm.api_key", "sk-test")
    cfg.set("llm.openai_url", mock_server)
    provider = get_provider(cfg)
    result = await provider.complete([Message(role="user", content="hi")])
    assert result == MOCK_REPLY


@pytest.mark.asyncio
async def test_ollama_complete(tmp_path, mock_server):
    cfg = Config(data_dir=tmp_path)
    cfg.set("llm.provider", "ollama")
    cfg.set("llm.ollama_url", mock_server)
    provider = get_provider(cfg)
    result = await provider.complete([Message(role="user", content="hi")])
    assert result == MOCK_REPLY


@pytest.mark.asyncio
async def test_claude_stream(tmp_path, mock_server):
    cfg = Config(data_dir=tmp_path)
    cfg.set("llm.provider", "claude")
    cfg.set("llm.api_key", "sk-ant-test")
    cfg.set("llm.claude_url", mock_server)
    provider = get_provider(cfg)
    chunks = []
    async for chunk in provider.stream([Message(role="user", content="hi")]):
        chunks.append(chunk)
    assert len(chunks) > 0
    assert "".join(chunks) == MOCK_REPLY.replace("-", "")


@pytest.mark.asyncio
async def test_test_connection(tmp_path, mock_server):
    cfg = Config(data_dir=tmp_path)
    cfg.set("llm.provider", "claude")
    cfg.set("llm.api_key", "sk-ant-test")
    cfg.set("llm.claude_url", mock_server)
    provider = get_provider(cfg)
    assert await provider.test_connection() is True
