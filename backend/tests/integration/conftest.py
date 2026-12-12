import os
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from alembic import command
from app.config import get_settings
from app.db.demo_seed import ensure_dev_personas
from app.db.session import dispose_engine, get_session_factory
from app.main import create_app


@pytest.fixture(scope="session", autouse=True)
def configure_test_env() -> None:
    test_db_url = os.environ.get(
        "TEST_DATABASE_URL",
        "postgresql+asyncpg://rankd:rankd@postgres:5432/rankd_test",
    )
    os.environ["DATABASE_URL"] = test_db_url
    os.environ["APP_ENV"] = "test"
    os.environ["DEV_AUTH_BYPASS"] = "true"
    os.environ["AUTH_URL"] = "http://testserver"
    os.environ["AUTH_SECRET"] = "test-secret-key-at-least-32-characters-long"
    os.environ["AUTHENTIK_ADMIN_GROUP"] = "leaderboard-admins"
    get_settings.cache_clear()

    alembic_cfg = Config("alembic.ini")
    command.upgrade(alembic_cfg, "head")


@pytest_asyncio.fixture
async def db_session() -> AsyncIterator[AsyncSession]:
    await dispose_engine()
    factory = get_session_factory()
    async with factory() as session:
        await session.execute(
            text("TRUNCATE TABLE score_submissions, team_members, teams, games, users CASCADE")
        )
        await session.commit()
        yield session
    await dispose_engine()


@pytest_asyncio.fixture
async def client(db_session: AsyncSession) -> AsyncIterator[AsyncClient]:
    await ensure_dev_personas(db_session)
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac
