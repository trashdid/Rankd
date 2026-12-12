#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "=========================================="
echo " Gate 1A: Backend Lint & Strict Type Check"
echo "=========================================="
cd "${ROOT_DIR}/backend"
uv run ruff check .
uv run ruff format --check .
uv run mypy --strict app tests

echo "=========================================="
echo " Gate 2 & 3: Backend Unit, Property & PG Integration Tests"
echo "=========================================="
uv run pytest -v

echo "=========================================="
echo " Gate 1B: Frontend Type Check, Lint & Build"
echo "=========================================="
cd "${ROOT_DIR}/frontend"
npx tsc --noEmit
npm run lint
npm run build

echo "=========================================="
echo " All Gates 1-3 Passed!"
echo "=========================================="
