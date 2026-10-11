#!/bin/bash
# Start server, run performance tests, cleanup
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Kill any existing server on port 8000
kill $(lsof -ti:8000) 2>/dev/null || true
sleep 2

# Start server
python3 start_server.py &
SERVER_PID=$!

echo "Waiting for server to start..."

for i in $(seq 1 25); do
  if curl -sf http://localhost:8000/ > /dev/null 2>&1; then
    echo "Server ready (PID=$SERVER_PID)"
    break
  fi
  if [ "$i" = "25" ]; then
    echo "Server failed to start"
    kill $SERVER_PID 2>/dev/null || true
    exit 1
  fi
  sleep 1
done

# Run performance tests
python3 test_performance.py
PERF_EXIT=$?

# Kill server
kill $SERVER_PID 2>/dev/null || true
sleep 1
kill -9 $SERVER_PID 2>/dev/null || true

echo ""
echo "Perf test exit code: $PERF_EXIT"
exit $PERF_EXIT
