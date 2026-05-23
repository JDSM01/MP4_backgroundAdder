#!/usr/bin/env bash
# Start both backend and frontend with a single command.
# Press Ctrl+C to stop both.

set -e

cleanup() {
  echo ""
  echo "Stopping services..."
  kill $BACKEND_PID $FRONTEND_PID 2>/dev/null
  wait $BACKEND_PID $FRONTEND_PID 2>/dev/null
  echo "Done."
}
trap cleanup EXIT INT TERM

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"

# Backend
echo "Starting backend on http://localhost:8000 ..."
cd "$ROOT_DIR/backend"
source .venv/bin/activate
PYTHONPATH=. uvicorn app.main:app --port 8000 --reload &
BACKEND_PID=$!

# Frontend
echo "Starting frontend on http://localhost:5173 ..."
cd "$ROOT_DIR/frontend"
npm run dev &
FRONTEND_PID=$!

echo ""
echo "✅ Both running. Press Ctrl+C to stop."
wait
