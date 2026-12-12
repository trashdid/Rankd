.PHONY: dev backend frontend check test lint migrate seed e2e

dev: migrate
	@echo "Starting FastAPI (8000) and Vite (5173)..."
	@bash -c 'trap "kill 0" EXIT; \
		(cd backend && uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000) & \
		(cd frontend && npm run dev -- --host 0.0.0.0 --port 5173) & \
		wait'

backend:
	cd backend && uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

frontend:
	cd frontend && npm run dev -- --host 0.0.0.0 --port 5173

check:
	bash scripts/check-all.sh

test:
	cd backend && uv run pytest -v

lint:
	cd backend && uv run ruff check . && uv run mypy --strict app tests
	cd frontend && npx tsc --noEmit && npm run lint

migrate:
	cd backend && uv run alembic upgrade head

seed:
	cd backend && uv run python -m app.db.demo_seed

e2e:
	python3 scripts/verify_e2e.py
