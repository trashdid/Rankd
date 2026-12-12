# Rankd

**Rankd** is a self-hosted, multi-game leaderboard web application supporting customizable individual and team scoring rules, weighted team averages, expandable math breakdowns, standard OpenID Connect (OIDC) authentication, and single-container Docker deployment.

## Features

- **Template-Driven + Fully Custom Game Builder**: Create games from 6 curated templates (*Squad Team Average*, *Squad Weighted Average*, *Arcade / High Score*, *Time Trial / Low-Score Wins*, *Season Points / Cumulative*, *Moderated Tournament*) or configure every rule manually with a live formula preview.
- **Pluggable Exact-Decimal Scoring Engine**:
  - Score direction: `DESC` (higher wins) or `ASC` (lower wins)
  - Individual strategies: `average`, `best`, `sum`, `latest`
  - Team strategies: `unweighted_average` (default), `sum`, `best`, or opt-in weighted strategies (`weighted_average`, `submission_weighted`), plus solo-only mode
  - Competition ties (`1, 2, 2, 4`), timeframe filters (`Today` default, `This Week`, `This Month`, `All-Time`), and expandable member/submission math breakdowns.
- **OpenID Connect (OIDC) + RBAC**: Provider-agnostic Authorization Code + PKCE login, RP-Initiated Logout (`end_session_endpoint`), server-signed `HttpOnly` session cookies, automatic admin sync from `AUTH_ADMIN_GROUP`, and fail-closed `DEV_AUTH_BYPASS` protection.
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

1. Start from [`deploy/nginx.conf.example`](deploy/nginx.conf.example) to configure HTTPS, request rate limiting, `client_max_body_size 64k`, and `X-Forwarded-*` headers. Avoid adding duplicate HSTS headers in your reverse proxy since Rankd emits `Strict-Transport-Security` automatically when `AUTH_URL` uses `https://`.
2. Set `AUTH_URL=https://<your-rankd-domain>` and `DATABASE_URL` in `.env`.
3. Set `FORWARDED_ALLOW_IPS` to the IP address or CIDR of your reverse proxy (defaults to `127.0.0.1,172.16.0.0/12` so host-local proxies reaching the container across Docker's bridge NAT are accepted).
4. In `APP_ENV=production`, interactive OpenAPI docs (`/docs`, `/redoc`, `/openapi.json`) are disabled and `/api/health` redacts `migration_head`.

### OpenID Connect (OIDC) Provider Setup

Rankd works with any standard OpenID Connect provider (such as Keycloak, Authentik, Authelia, Pocket ID, Okta, or Microsoft Entra ID):

1. In your identity provider, create a confidential **OAuth2 / OIDC Client**:
   - **Grant type**: Authorization Code with PKCE (`S256`)
   - **Redirect URI**: `https://<your-rankd-domain>/api/auth/callback`
   - **Post-logout redirect URI**: `https://<your-rankd-domain>/` (used by OIDC RP-Initiated Logout via `end_session_endpoint` to terminate the IdP session and return to the login flow)
   - **Scopes & groups claim**: ensure the client includes `openid`, `profile`, `email`, and exposes user group membership in a claim (default `groups`, configurable via `AUTH_SCOPES` and `AUTH_GROUPS_CLAIM`—dot-delimited nested claims such as `realm_access.roles` are supported).
2. Create an admin group named `leaderboard-admins` (or set `AUTH_ADMIN_GROUP` in `.env`) and assign your admin users to it.
3. Set `AUTH_ISSUER` (the base issuer URL serving `/.well-known/openid-configuration`), `AUTH_CLIENT_ID`, `AUTH_CLIENT_SECRET`, and `AUTH_URL` in `.env`.
   - Note: If your provider distinguishes between app-only and full SSO logout flows, configure the client's logout/invalidation flow to terminate the SSO session so signing out of Rankd returns users to the identity provider login screen.

> **Note**: Production boots cleanly with zero hardcoded games. Sign in as an admin to launch the First-Game Setup Wizard.
