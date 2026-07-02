#!/bin/bash
PORT=${1:-8580}
kill $(lsof -ti:$PORT) 2>/dev/null
sleep 0.5
cd "$(dirname "$0")/.."
.venv/bin/python -c "
from jobhunt.cli import main
import sys
sys.argv = ['jobhunt', 'serve', '--port', '$PORT', '--no-open']
main()
" &
sleep 2
if curl -s -o /dev/null -w '' http://localhost:$PORT/; then
  echo "✓ JobHunt running on http://localhost:$PORT"
else
  echo "✗ Failed to start"
fi
