import io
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


class FakeProc:
    def __init__(self, text):
        self.stdout = io.StringIO(text)
        self.killed = False

    def poll(self):
        return 0 if self.killed else None

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        return 0


def test_stream_events_fallback_on_bad_first_line(monkeypatch):
    monkeypatch.setattr(
        claude_proxy.subprocess, "Popen", lambda *a, **k: FakeProc("not json\n")
    )
    monkeypatch.setattr(claude_proxy, "run_claude_cli", lambda p, s=None: "fallback text")

    frames = list(claude_proxy.stream_events("hi", None, "m"))
    joined = "".join(frames)
    assert "message_start" in joined
    assert "fallback text" in joined
    assert "message_stop" in joined


def test_stream_events_result_only_older_cli(monkeypatch):
    text = (
        json.dumps({"type": "system", "subtype": "init"}) + "\n"
        + json.dumps({"type": "result", "subtype": "success", "result": "full text"}) + "\n"
    )
    monkeypatch.setattr(claude_proxy.subprocess, "Popen", lambda *a, **k: FakeProc(text))

    frames = list(claude_proxy.stream_events("hi", None, "m"))
    joined = "".join(frames)
    assert joined.count("event: content_block_delta") == 1
    assert "full text" in joined
    assert "message_stop" in joined


def test_stream_events_total_failure_yields_error_event(monkeypatch):
    def boom(*args, **kwargs):
        raise FileNotFoundError("claude not found")

    def boom_run(prompt, system=None):
        raise RuntimeError("claude not found")

    monkeypatch.setattr(claude_proxy.subprocess, "Popen", boom)
    monkeypatch.setattr(claude_proxy, "run_claude_cli", boom_run)

    frames = list(claude_proxy.stream_events("hi", None, "m"))
    joined = "".join(frames)
    assert "event: error" in joined
    assert "claude not found" in joined


def test_stream_events_kills_proc_on_generator_close(monkeypatch):
    lines = [json.dumps({"type": "system", "subtype": "init"})]
    lines.extend(
        json.dumps({
            "type": "stream_event",
            "event": {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "text_delta", "text": "x"},
            },
        })
        for _ in range(50)
    )
    text = "\n".join(lines) + "\n"
    fake = FakeProc(text)
    monkeypatch.setattr(claude_proxy.subprocess, "Popen", lambda *a, **k: fake)

    gen = claude_proxy.stream_events("hi", None, "m")
    for _ in range(3):
        next(gen)
    gen.close()

    assert fake.killed is True
