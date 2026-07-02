"""Claude API proxy: wraps `claude -p` as a local Claude Messages API server.

Usage:
    python scripts/claude_proxy.py [--port 8900]

Then configure jobhunt:
    claude_url = "http://localhost:8900"
    api_key = "proxy"  (any non-empty string)

The proxy accepts POST /v1/messages in Claude API format,
runs the prompt through `claude -p`, and returns a standard response.
"""
import argparse
import itertools
import json
import subprocess
import threading
import uuid

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse

app = FastAPI(title="Claude Proxy")


def run_claude_cli(prompt: str, system: str | None = None) -> str:
    cmd = ["claude", "-p"]
    if system:
        cmd.extend(["--system-prompt", system])
    cmd.append(prompt)
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        raise RuntimeError(f"claude -p failed: {result.stderr}")
    return result.stdout.strip()


def _extract_delta(parsed: dict) -> str | None:
    if parsed.get("type") == "stream_event":
        event = parsed.get("event", {})
        if event.get("type") == "content_block_delta":
            delta = event.get("delta", {})
            if delta.get("type") == "text_delta":
                return delta.get("text")
    return None


def _extract_result(parsed: dict) -> str | None:
    if parsed.get("type") == "result":
        return parsed.get("result") or ""
    return None


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _open_events(msg_id: str, model: str):
    yield _sse("message_start", {"type": "message_start", "message": {
        "id": msg_id, "type": "message", "role": "assistant", "content": [],
        "model": model, "usage": {"input_tokens": 0, "output_tokens": 0}}})
    yield _sse("content_block_start", {"type": "content_block_start", "index": 0,
                                       "content_block": {"type": "text", "text": ""}})


def _close_events(token_estimate: int):
    yield _sse("content_block_stop", {"type": "content_block_stop", "index": 0})
    yield _sse("message_delta", {"type": "message_delta",
                                 "delta": {"stop_reason": "end_turn"},
                                 "usage": {"output_tokens": token_estimate}})
    yield _sse("message_stop", {"type": "message_stop"})


def _delta_event(text: str) -> str:
    return _sse("content_block_delta", {"type": "content_block_delta", "index": 0,
                                        "delta": {"type": "text_delta", "text": text}})


def _fake_stream_events(text: str, model: str):
    msg_id = f"msg_{uuid.uuid4().hex[:12]}"
    yield from _open_events(msg_id, model)
    chunk_size = 20
    for i in range(0, len(text), chunk_size):
        yield _delta_event(text[i:i + chunk_size])
    yield from _close_events(len(text.split()))


def stream_events(prompt: str, system: str | None, model: str):
    """Real streaming via `claude -p --output-format stream-json`.

    Falls back to blocking + fake chunking if the CLI or format is unavailable.
    """
    cmd = ["claude", "-p", "--verbose",
           "--output-format", "stream-json", "--include-partial-messages"]
    if system:
        cmd.extend(["--system-prompt", system])
    cmd.append(prompt)

    proc = None
    try:
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        )
        watchdog = threading.Timer(30, lambda: proc.kill() if proc.poll() is None else None)
        watchdog.start()
        try:
            first_line = proc.stdout.readline()
        finally:
            watchdog.cancel()
        json.loads(first_line)
    except (OSError, ValueError):
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except Exception:
                pass
        try:
            text = run_claude_cli(prompt, system)
        except Exception as exc:
            yield _sse("error", {"type": "error", "error": {"type": "api_error", "message": str(exc)}})
            return
        yield from _fake_stream_events(text, model)
        return

    try:
        msg_id = f"msg_{uuid.uuid4().hex[:12]}"
        yield from _open_events(msg_id, model)
        total = 0
        saw_delta = False
        result_text = None
        for line in itertools.chain([first_line], proc.stdout):
            line = line.strip()
            if not line:
                continue
            try:
                parsed = json.loads(line)
            except json.JSONDecodeError:
                continue
            delta = _extract_delta(parsed)
            if delta:
                saw_delta = True
                total += len(delta.split())
                yield _delta_event(delta)
                continue
            result = _extract_result(parsed)
            if result is not None:
                result_text = result
        proc.wait(timeout=180)
        if not saw_delta and result_text:
            total = len(result_text.split())
            yield _delta_event(result_text)
        yield from _close_events(total)
    finally:
        if proc.poll() is None:
            try:
                proc.kill()
                proc.wait(timeout=5)
            except Exception:
                pass


@app.post("/v1/messages")
async def messages(request: Request):
    body = await request.json()
    messages = body.get("messages", [])
    system = body.get("system", None)
    stream = body.get("stream", False)

    prompt_parts = []
    for m in messages:
        prefix = "User" if m["role"] == "user" else "Assistant"
        prompt_parts.append(f"{prefix}: {m['content']}")
    prompt = "\n\n".join(prompt_parts)

    if stream:
        return StreamingResponse(
            stream_events(prompt, system, body.get("model", "claude-proxy")),
            media_type="text/event-stream",
        )

    text = run_claude_cli(prompt, system)
    return {
        "id": f"msg_{uuid.uuid4().hex[:12]}",
        "type": "message",
        "role": "assistant",
        "content": [{"type": "text", "text": text}],
        "model": body.get("model", "claude-proxy"),
        "stop_reason": "end_turn",
        "usage": {"input_tokens": 0, "output_tokens": len(text.split())},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8900)
    args = parser.parse_args()
    print(f"Claude proxy running at http://localhost:{args.port}")
    print(f"Configure jobhunt: llm.claude_url = http://localhost:{args.port}")
    uvicorn.run(app, host="127.0.0.1", port=args.port)
