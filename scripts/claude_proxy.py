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
import json
import subprocess
import time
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
        text = run_claude_cli(prompt, system)

        def generate():
            msg_id = f"msg_{uuid.uuid4().hex[:12]}"
            yield f"event: message_start\ndata: {json.dumps({'type': 'message_start', 'message': {'id': msg_id, 'type': 'message', 'role': 'assistant', 'content': [], 'model': body.get('model', 'claude-proxy'), 'usage': {'input_tokens': 0, 'output_tokens': 0}}})}\n\n"
            yield f"event: content_block_start\ndata: {json.dumps({'type': 'content_block_start', 'index': 0, 'content_block': {'type': 'text', 'text': ''}})}\n\n"

            chunk_size = 20
            for i in range(0, len(text), chunk_size):
                chunk = text[i : i + chunk_size]
                yield f"event: content_block_delta\ndata: {json.dumps({'type': 'content_block_delta', 'index': 0, 'delta': {'type': 'text_delta', 'text': chunk}})}\n\n"

            yield f"event: content_block_stop\ndata: {json.dumps({'type': 'content_block_stop', 'index': 0})}\n\n"
            yield f"event: message_delta\ndata: {json.dumps({'type': 'message_delta', 'delta': {'stop_reason': 'end_turn'}, 'usage': {'output_tokens': len(text.split())}})}\n\n"
            yield f"event: message_stop\ndata: {json.dumps({'type': 'message_stop'})}\n\n"

        return StreamingResponse(generate(), media_type="text/event-stream")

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
    print("Configure jobhunt: llm.claude_url = http://localhost:{args.port}")
    uvicorn.run(app, host="127.0.0.1", port=args.port)
