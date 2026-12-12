#!/usr/bin/env bash
set -euo pipefail

# In non-production with multiple workers, generate one shared ephemeral secret
# before spawning workers so all workers sign/verify cookies with the same key.
if [[ "${APP_ENV:-production}" != "production" && -z "${AUTH_SECRET:-}" ]]; then
  AUTH_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
  export AUTH_SECRET
fi

MAX_ATTEMPTS="${DB_CONNECT_MAX_ATTEMPTS:-10}"
RETRY_SECONDS="${DB_CONNECT_RETRY_SECONDS:-2}"

echo "==> Running database migrations..."
attempt=1
until alembic upgrade head; do
  if (( attempt >= MAX_ATTEMPTS )); then
    echo "ERROR: Database migrations failed after ${MAX_ATTEMPTS} attempts." >&2
    exit 1
  fi
  echo "==> Database not ready or migration failed (attempt ${attempt}/${MAX_ATTEMPTS}); retrying in ${RETRY_SECONDS}s..." >&2
  attempt=$((attempt + 1))
  sleep "${RETRY_SECONDS}"
done

echo "==> Starting Rankd server..."
exec uvicorn app.main:app \
  --host 0.0.0.0 \
  --port "${PORT:-8000}" \
  --workers "${WEB_CONCURRENCY:-2}" \
  --proxy-headers \
  --forwarded-allow-ips="${FORWARDED_ALLOW_IPS:-127.0.0.1,172.16.0.0/12}"
