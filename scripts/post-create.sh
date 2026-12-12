#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "==> Waiting for PostgreSQL..."
until pg_isready -h postgres -p 5432 -U rankd -d rankd >/dev/null 2>&1; do
  sleep 1
done
echo "==> PostgreSQL is ready."

if [ -f "${ROOT_DIR}/backend/pyproject.toml" ]; then
  echo "==> Syncing backend Python dependencies with uv..."
  cd "${ROOT_DIR}/backend"
  if [ -f "uv.lock" ]; then
    uv sync --frozen || uv sync
  else
    uv sync
  fi

  if [ -f "alembic.ini" ]; then
    echo "==> Running Alembic migrations..."
    uv run alembic upgrade head
  fi

  if [ "${DEV_AUTH_BYPASS:-false}" = "true" ] && [ "${SEED_DEMO_DATA:-false}" = "true" ]; then
    echo "==> Seeding dev personas and demo data..."
    uv run python -m app.db.demo_seed || true
  fi
fi

if [ -f "${ROOT_DIR}/frontend/package.json" ]; then
  echo "==> Installing frontend Node dependencies..."
  sudo chown -R "$(id -u):$(id -g)" "${ROOT_DIR}/frontend/node_modules" 2>/dev/null || true
  cd "${ROOT_DIR}/frontend"
  npm install
fi

echo "==> Dev container bootstrap complete!"
