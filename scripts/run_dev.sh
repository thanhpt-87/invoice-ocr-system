#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
# run_dev.sh — Local development launcher
#
# Usage:
#   bash scripts/run_dev.sh web      # Start FastAPI server
#   bash scripts/run_dev.sh worker   # Start Celery worker
#   bash scripts/run_dev.sh all      # Start both (requires tmux or two terminals)
# ─────────────────────────────────────────────────────────────────────────────

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"

cd "$PROJECT_ROOT"

# Ensure storage directories exist
mkdir -p storage/uploads storage/outputs

# Default environment (override via .env or exports)
export PYTHONPATH="${PYTHONPATH:-$PROJECT_ROOT}"
export REDIS_URL="${REDIS_URL:-redis://localhost:6379/0}"
export UPLOAD_DIR="${UPLOAD_DIR:-storage/uploads}"
export OUTPUT_DIR="${OUTPUT_DIR:-storage/outputs}"
export MAX_UPLOAD_SIZE_MB="${MAX_UPLOAD_SIZE_MB:-20}"
export LOG_LEVEL="${LOG_LEVEL:-DEBUG}"
export OCR_USE_GPU="${OCR_USE_GPU:-false}"
export OCR_LANGUAGE="${OCR_LANGUAGE:-en}"
export PDF_DPI="${PDF_DPI:-300}"

MODE="${1:-web}"

case "$MODE" in
  web)
    echo "▶ Starting FastAPI development server on http://localhost:8000"
    uvicorn app.main:app \
      --host 0.0.0.0 \
      --port 8000 \
      --reload \
      --log-level debug
    ;;

  worker)
    echo "▶ Starting Celery worker (concurrency=1)"
    celery -A workers.worker.celery_app worker \
      --loglevel=debug \
      --concurrency=1
    ;;

  all)
    echo "▶ Starting both web server and Celery worker"
    echo "   (Ctrl+C to stop; logs may interleave)"
    # Run both in background, kill on exit
    trap 'kill $(jobs -p) 2>/dev/null' EXIT
    uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload &
    celery -A workers.worker.celery_app worker --loglevel=info --concurrency=1 &
    wait
    ;;

  *)
    echo "Usage: $0 {web|worker|all}"
    exit 1
    ;;
esac
