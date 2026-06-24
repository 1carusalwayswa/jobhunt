"""Local mock server that simulates Claude and OpenAI API endpoints.

Runs as a FastAPI app on a random port. Returns deterministic responses
so tests can assert on actual HTTP round-trips instead of mocking SDKs.
"""
import json
import threading
import time
from contextlib import contextmanager

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse

mock_app = FastAPI()

MOCK_REPLY = "mock-llm-response"


@mock_app.post("/v1/messages")
async def claude_messages(request: Request):
    body = await request.json()
    stream = body.get("stream", False)
    if stream:
        def generate():
            msg_start = {
                "type": "message_start",
                "message": {
                    "id": "msg_mock",
                    "type": "message",
                    "role": "assistant",
                    "content": [],
                    "model": body.get("model", "mock"),
                    "stop_reason": None,
                    "stop_sequence": None,
                    "usage": {"input_tokens": 10, "output_tokens": 0},
                },
            }
            yield f"event: message_start\ndata: {json.dumps(msg_start)}\n\n"
            cb_start = {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}
            yield f"event: content_block_start\ndata: {json.dumps(cb_start)}\n\n"
            for word in MOCK_REPLY.split("-"):
                event = {
                    "type": "content_block_delta",
                    "index": 0,
                    "delta": {"type": "text_delta", "text": word},
                }
                yield f"event: content_block_delta\ndata: {json.dumps(event)}\n\n"
            yield f"event: content_block_stop\ndata: {json.dumps({'type': 'content_block_stop', 'index': 0})}\n\n"
            msg_delta = {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None}, "usage": {"output_tokens": 5}}
            yield f"event: message_delta\ndata: {json.dumps(msg_delta)}\n\n"
            yield f"event: message_stop\ndata: {json.dumps({'type': 'message_stop'})}\n\n"
        return StreamingResponse(generate(), media_type="text/event-stream")
    reply = getattr(mock_app.state, "custom_reply", MOCK_REPLY)
    return {
        "id": "msg_mock",
        "type": "message",
        "role": "assistant",
        "content": [{"type": "text", "text": reply}],
        "model": body.get("model", "mock"),
        "stop_reason": "end_turn",
        "usage": {"input_tokens": 10, "output_tokens": 5},
    }


@mock_app.post("/v1/chat/completions")
async def openai_completions(request: Request):
    body = await request.json()
    stream = body.get("stream", False)
    if stream:
        def generate():
            for word in MOCK_REPLY.split("-"):
                chunk = {
                    "choices": [{"delta": {"content": word}, "index": 0, "finish_reason": None}]
                }
                yield f"data: {json.dumps(chunk)}\n\n"
            yield "data: [DONE]\n\n"
        return StreamingResponse(generate(), media_type="text/event-stream")
    return {
        "id": "chatcmpl-mock",
        "object": "chat.completion",
        "choices": [{
            "index": 0,
            "message": {"role": "assistant", "content": MOCK_REPLY},
            "finish_reason": "stop",
        }],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    }


@mock_app.post("/api/chat")
async def ollama_chat(request: Request):
    body = await request.json()
    stream = body.get("stream", False)
    if stream:
        def generate():
            for word in MOCK_REPLY.split("-"):
                yield json.dumps({"message": {"role": "assistant", "content": word}, "done": False}) + "\n"
            yield json.dumps({"message": {"role": "assistant", "content": ""}, "done": True}) + "\n"
        return StreamingResponse(generate(), media_type="application/x-ndjson")
    return {"message": {"role": "assistant", "content": MOCK_REPLY}, "done": True}


@contextmanager
def run_mock_server():
    """Start the mock server in a background thread, yield its base URL."""
    import socket
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()

    config = uvicorn.Config(mock_app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    # Wait for server to be ready
    for _ in range(50):
        try:
            import httpx
            httpx.get(f"http://127.0.0.1:{port}/docs")
            break
        except Exception:
            time.sleep(0.1)

    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=3)
