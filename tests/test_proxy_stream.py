import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

import claude_proxy  # noqa: E402


def test_extract_delta_from_stream_event():
    line = {
        "type": "stream_event",
        "event": {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "text_delta", "text": "Hello"},
        },
    }
    assert claude_proxy._extract_delta(line) == "Hello"


def test_extract_delta_ignores_other_events():
    assert claude_proxy._extract_delta({"type": "system", "subtype": "init"}) is None
    assert claude_proxy._extract_delta({
        "type": "stream_event",
        "event": {"type": "message_start"},
    }) is None


def test_extract_result():
    assert claude_proxy._extract_result(
        {"type": "result", "subtype": "success", "result": "full text"}
    ) == "full text"
    assert claude_proxy._extract_result({"type": "assistant"}) is None


def test_stream_events_fallback_on_popen_failure(monkeypatch):
    def boom(*args, **kwargs):
        raise FileNotFoundError("claude not found")

    monkeypatch.setattr(claude_proxy.subprocess, "Popen", boom)
    monkeypatch.setattr(claude_proxy, "run_claude_cli", lambda p, s=None: "fallback text")

    frames = list(claude_proxy.stream_events("hi", None, "m"))
    joined = "".join(frames)
    assert "message_start" in joined
    assert "fallback text" in joined
    assert "message_stop" in joined
