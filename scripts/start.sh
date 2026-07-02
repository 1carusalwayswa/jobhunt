#!/bin/bash
set -e

APP_PORT=${1:-8580}
PROXY_PORT=${2:-8900}
PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
VENV="$PROJECT_DIR/.venv/bin/python"
LOG_DIR="$PROJECT_DIR/logs"
mkdir -p "$LOG_DIR"

cleanup() {
  echo "Stopping services..."
  [ -n "$PROXY_PID" ] && kill "$PROXY_PID" 2>/dev/null
  [ -n "$APP_PID" ] && kill "$APP_PID" 2>/dev/null
  wait 2>/dev/null
  echo "Done."
}
trap cleanup EXIT INT TERM

# Kill existing processes on these ports
lsof -ti:"$APP_PORT" 2>/dev/null | xargs kill 2>/dev/null || true
lsof -ti:"$PROXY_PORT" 2>/dev/null | xargs kill 2>/dev/null || true
sleep 0.5

# Auto-configure proxy in ~/.jobhunt/config.toml if not yet set
# (only when provider is claude and no claude_url — never clobber an existing setup)
"$VENV" - "$PROXY_PORT" <<'PY'
import sys
from jobhunt.config import Config

port = sys.argv[1]
config = Config()
if config.get("llm.provider") == "claude" and not config.get("llm.claude_url"):
    config.set("llm.claude_url", f"http://localhost:{port}")
    if not config.get("llm.api_key"):
        config.set("llm.api_key", "proxy")
    config.save()
    print(f"Auto-configured proxy URL → localhost:{port} ({config.config_path})")
PY

# 1) Start Claude API proxy
echo "Starting Claude API proxy on :$PROXY_PORT ..."
"$VENV" "$PROJECT_DIR/scripts/claude_proxy.py" --port "$PROXY_PORT" \
  > "$LOG_DIR/proxy.log" 2>&1 &
PROXY_PID=$!
sleep 1

if ! kill -0 "$PROXY_PID" 2>/dev/null; then
  echo "✗ Proxy failed to start — check $LOG_DIR/proxy.log"
  exit 1
fi
echo "✓ Proxy PID=$PROXY_PID"

# 2) Start JobHunt app
echo "Starting JobHunt on :$APP_PORT ..."
"$VENV" -m uvicorn jobhunt.app:create_app --factory \
  --host 127.0.0.1 --port "$APP_PORT" \
  > "$LOG_DIR/app.log" 2>&1 &
APP_PID=$!
sleep 2

if ! kill -0 "$APP_PID" 2>/dev/null; then
  echo "✗ App failed to start — check $LOG_DIR/app.log"
  exit 1
fi

# 3) Smoke test
if curl -s -o /dev/null -w '' "http://localhost:$APP_PORT/api/scanner/status"; then
  echo "✓ App PID=$APP_PID"
  echo ""
  echo "════════════════════════════════════════"
  echo "  JobHunt     → http://localhost:$APP_PORT"
  echo "  Claude Proxy → http://localhost:$PROXY_PORT"
  echo "  Logs        → $LOG_DIR/"
  echo "════════════════════════════════════════"
  echo ""
  echo "Press Ctrl+C to stop all services."
else
  echo "✗ App started but API unreachable"
  exit 1
fi

wait
