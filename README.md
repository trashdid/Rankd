# Rankd

**Rankd** is a self-hosted, multi-game leaderboard web application supporting customizable individual and team scoring rules, weighted team averages, expandable math breakdowns, Authentik OIDC authentication, and single-container Docker deployment.

## Features

- **Template-Driven + Fully Custom Game Builder**: Create games from 6 curated templates (*Squad Team Average*, *Squad Weighted Average*, *Arcade / High Score*, *Time Trial / Low-Score Wins*, *Season Points / Cumulative*, *Moderated Tournament*) or configure every rule manually with a live formula preview.
- **Pluggable Exact-Decimal Scoring Engine**:
  - Score direction: `DESC` (higher wins) or `ASC` (lower wins)
  - Individual strategies: `average`, `best`, `sum`, `latest`
  - Team strategies: `unweighted_average` (default), `sum`, `best`, or opt-in weighted strategies (`weighted_average`, `submission_weighted`), plus solo-only mode
  - Competition ties (`1, 2, 2, 4`), timeframe filters (`Today` default, `This Week`, `This Month`, `All-Time`), and expandable member/submission math breakdowns.
- **Authentik OIDC + RBAC**: Authorization Code + PKCE login, server-signed `HttpOnly` session cookies, automatic admin sync from `AUTHENTIK_ADMIN_GROUP`, and fail-closed `DEV_AUTH_BYPASS` protection.
- **PostgreSQL 19 Integrity**: Enforces per-game team uniqueness (`UNIQUE(game_id, user_id)`), positive member weights (`CHECK(weight > 0)`), and composite team/game foreign keys directly in the schema.

---

## Local Development (VS Code / Antigravity Dev Container)

No local Python, Node, `uv`, or PostgreSQL installation is required—only Docker.

1. Open this repository in VS Code or Antigravity and choose **Reopen in Container** (`.devcontainer/`).
2. `scripts/post-create.sh` automatically syncs backend dependencies (`uv`), installs frontend packages (`npm`), runs Alembic migrations against `rankd`, and seeds dev personas + sample games (`DEV_AUTH_BYPASS=true`).
3. Start both backend (`:8000`) and frontend (`:5173`) with hot reload:
   ```bash
   make dev
   ```
4. Run the full verification suite (Ruff, Mypy strict, Pytest unit/property/Postgres integration tests, TypeScript, ESLint, Vite build):
   ```bash
   make check
   ```

---

## Production Self-Hosting (Single Image + Your Own PostgreSQL)

Rankd ships as a **single stateless container image** bundling both the compiled React SPA and the FastAPI backend. It requires **no host volumes or local files**—just point `DATABASE_URL` at your own PostgreSQL 15+ database (managed cloud Postgres or self-hosted).

1. Create a dedicated least-privilege PostgreSQL role and database (no `SUPERUSER` or extensions required):
   ```sql
   CREATE USER rankd WITH PASSWORD 'replace-with-strong-password';
   CREATE DATABASE rankd OWNER rankd;
   ```
2. Copy `.env.example` to `.env` and fill in your values:
   ```bash
   cp .env.example .env
   ```
   Generate a strong `AUTH_SECRET`:
   ```bash
   openssl rand -hex 32
   ```
   Set `DATABASE_URL` to your PostgreSQL connection string (standard `postgres://` / `postgresql://` URIs and `?sslmode=require` are automatically normalized for `asyncpg`).
3. Start Rankd:
   ```bash
   docker compose up -d
   ```
   The container runs as non-root (`UID 10001`) with a read-only root filesystem, automatically runs `alembic upgrade head` (with retry and a PostgreSQL advisory lock) on startup, and serves both the API (`/api/*`) and React SPA (`/`) on loopback `127.0.0.1:8000`.

> **Optional Bundled PostgreSQL**: If you want Docker Compose to also run an isolated local PostgreSQL 19 container (on an `internal: true` network with a named volume), set `POSTGRES_PASSWORD` in `.env` and run:
> ```bash
> docker compose -f docker-compose.yml -f docker-compose.bundled-db.yml up -d
> ```

> **PostgreSQL on the Same Host OS**: If your database runs directly on the Docker host rather than a remote server, uncomment `extra_hosts: ["host.docker.internal:host-gateway"]` in `docker-compose.yml` and point `DATABASE_URL` at `host.docker.internal:5432`.

### Reverse-Proxy & TLS Deployment

Rankd binds to `127.0.0.1:8000` by default and expects to sit behind a TLS-terminating reverse proxy (such as Nginx, Caddy, or Traefik):

1. Start from [`deploy/nginx.conf.example`](deploy/nginx.conf.example) to configure HTTPS, request rate limiting, `client_max_body_size 64k`, and `X-Forwarded-*` headers.
   - **Nginx Proxy Manager (NPM)**: Place `limit_req_zone` directives in `/data/nginx/custom/http_top.conf` (`http {}` context) and place `client_max_body_size 64k;` plus the `limit_req` location blocks in the Proxy Host's **Advanced** tab (`server {}` context). Avoid enabling duplicate HSTS headers in NPM since Rankd emits `Strict-Transport-Security` automatically when `AUTH_URL` uses `https://`.
2. Set `AUTH_URL=https://<your-rankd-domain>` and `DATABASE_URL` in `.env`.
3. Set `FORWARDED_ALLOW_IPS` to the IP address or CIDR of your reverse proxy (defaults to `127.0.0.1,172.16.0.0/12` so host-local proxies reaching the container across Docker's bridge NAT are accepted).
4. In `APP_ENV=production`, interactive OpenAPI docs (`/docs`, `/redoc`, `/openapi.json`) are disabled and `/api/health` redacts `migration_head`.

### Authentik OAuth2 / OIDC Provider Setup

1. In Authentik Admin, create a new **OAuth2/OpenID Provider**:
   - **Client type**: Confidential
   - **Redirect URIs**: `https://<your-rankd-domain>/api/auth/callback`
   - **Scopes**: `openid`, `profile`, `email`, and a `groups` scope mapping (included by default in Authentik's `ak-groups` / `profile` scope or custom Property Mapping returning `groups`).
2. Create an **Application** in Authentik linked to that provider (e.g. slug `rankd`).
3. Create a group named `leaderboard-admins` (or set `AUTHENTIK_ADMIN_GROUP` in `.env`) and add your admin users to it.
4. Set `AUTH_ISSUER`, `AUTH_CLIENT_ID`, `AUTH_CLIENT_SECRET`, and `AUTH_URL` in `.env`.

> **Note**: Production boots cleanly with zero hardcoded games. Sign in as an admin to launch the First-Game Setup Wizard.
