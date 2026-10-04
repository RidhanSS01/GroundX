#!/bin/bash
# Start all GroundX services locally (no Docker)

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"

echo "Starting Redis..."
brew services start redis 2>/dev/null

echo "Starting MongoDB..."
brew services start mongodb/brew/mongodb-community 2>/dev/null

echo "Starting Qdrant..."
pkill -f "qdrant" 2>/dev/null
cd "$PROJECT_ROOT" && "$SCRIPT_DIR/bin/qdrant" &
QDRANT_PID=$!
sleep 2

echo "Starting FastAPI..."
cd "$PROJECT_ROOT/backend" && source "$PROJECT_ROOT/env/bin/activate" && uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload &
UVICORN_PID=$!

echo ""
echo "All services starting..."
echo "  Qdrant:  http://localhost:6333"
echo "  MongoDB: mongodb://localhost:27017"
echo "  Redis:   redis://localhost:6379"
echo "  API:     http://localhost:8000"
echo "  Health:  http://localhost:8000/health"
echo ""
echo "Press Ctrl+C to stop FastAPI and Qdrant"

trap "kill $QDRANT_PID $UVICORN_PID 2>/dev/null; echo 'Stopped.'" EXIT
wait
