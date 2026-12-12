import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import Game, ScoreSubmission, Team, TeamMember, User
from app.db.session import dispose_engine, get_session_factory
from app.scoring.templates import get_template

DEV_PERSONAS: tuple[tuple[str, str, str, str, bool], ...] = (
    ("dev-admin", "admin", "Alex Admin", "admin@rankd.local", True),
    ("dev-alice", "alice", "Alice Vance", "alice@rankd.local", False),
    ("dev-bob", "bob", "Bob Chen", "bob@rankd.local", False),
    ("dev-carol", "carol", "Carol Diaz", "carol@rankd.local", False),
)


async def ensure_dev_personas(session: AsyncSession) -> dict[str, User]:
    users_by_username: dict[str, User] = {}
    for sub, username, display_name, email, is_admin in DEV_PERSONAS:
        res = await session.execute(select(User).where(User.authentik_sub == sub))
        user = res.scalar_one_or_none()
        if user is None:
            user = User(
                authentik_sub=sub,
                username=username,
                display_name=display_name,
                email=email,
                is_admin=is_admin,
            )
            session.add(user)
            await session.flush()
        users_by_username[username] = user
    await session.commit()
    return users_by_username


async def seed_demo_data() -> None:
    settings = get_settings()
    if settings.app_env == "production" or not settings.dev_auth_bypass:
        raise RuntimeError("Demo seeder may only run when DEV_AUTH_BYPASS=true in non-production.")

    factory = get_session_factory()
    async with factory() as session:
        users = await ensure_dev_personas(session)
        if not settings.seed_demo_data:
            return

        game_count = await session.scalar(select(func.count(Game.id)))
        if game_count and game_count > 0:
            return

        squad_tpl = get_template("squad_weighted")
        time_tpl = get_template("time_trial")
        assert squad_tpl is not None and time_tpl is not None

        g1 = Game(
            slug="squad-cup",
            name="Squad Cup",
            description="Weighted team average showcase — higher score wins.",
            template_key=squad_tpl.key,
            score_direction=squad_tpl.score_direction,
            individual_strategy=squad_tpl.individual_strategy,
            teams_enabled=squad_tpl.teams_enabled,
            team_strategy=squad_tpl.team_strategy,
            config_json=dict(squad_tpl.config),
            is_active=True,
        )
        g2 = Game(
            slug="speedrun-arena",
            name="Speedrun Arena",
            description="Time trial showcase — fastest lap time wins.",
            template_key=time_tpl.key,
            score_direction=time_tpl.score_direction,
            individual_strategy=time_tpl.individual_strategy,
            teams_enabled=time_tpl.teams_enabled,
            team_strategy=time_tpl.team_strategy,
            config_json=dict(time_tpl.config),
            is_active=True,
        )
        session.add_all([g1, g2])
        await session.flush()

        t_alpha = Team(game_id=g1.id, name="Team Alpha")
        t_beta = Team(game_id=g1.id, name="Team Beta")
        session.add_all([t_alpha, t_beta])
        await session.flush()

        session.add_all(
            [
                TeamMember(
                    team_id=t_alpha.id,
                    game_id=g1.id,
                    user_id=users["alice"].id,
                    weight=Decimal("1.0000"),
                ),
                TeamMember(
                    team_id=t_alpha.id,
                    game_id=g1.id,
                    user_id=users["bob"].id,
                    weight=Decimal("2.5000"),
                ),
                TeamMember(
                    team_id=t_alpha.id,
                    game_id=g1.id,
                    user_id=users["carol"].id,
                    weight=Decimal("1.5000"),
                ),
                TeamMember(
                    team_id=t_beta.id,
                    game_id=g1.id,
                    user_id=users["admin"].id,
                    weight=Decimal("1.0000"),
                ),
            ]
        )

        now = datetime.now(UTC)
        session.add_all(
            [
                ScoreSubmission(
                    game_id=g1.id,
                    user_id=users["alice"].id,
                    team_id=t_alpha.id,
                    score=Decimal("92.5000"),
                    notes="Clean opening match",
                    status="approved",
                    played_at=now - timedelta(hours=5),
                ),
                ScoreSubmission(
                    game_id=g1.id,
                    user_id=users["alice"].id,
                    team_id=t_alpha.id,
                    score=Decimal("87.5000"),
                    notes="Close finish",
                    status="approved",
                    played_at=now - timedelta(hours=2),
                ),
                ScoreSubmission(
                    game_id=g1.id,
                    user_id=users["bob"].id,
                    team_id=t_alpha.id,
                    score=Decimal("114.0000"),
                    notes="Personal best round",
                    status="approved",
                    played_at=now - timedelta(hours=3),
                ),
                ScoreSubmission(
                    game_id=g1.id,
                    user_id=users["admin"].id,
                    team_id=t_beta.id,
                    score=Decimal("101.0000"),
                    notes="Solo carry",
                    status="approved",
                    played_at=now - timedelta(hours=1),
                ),
                ScoreSubmission(
                    game_id=g2.id,
                    user_id=users["alice"].id,
                    team_id=None,
                    score=Decimal("41.2800"),
                    notes="Clean hairpin",
                    status="approved",
                    played_at=now - timedelta(hours=4),
                ),
                ScoreSubmission(
                    game_id=g2.id,
                    user_id=users["bob"].id,
                    team_id=None,
                    score=Decimal("43.9500"),
                    notes="Minor wall tap",
                    status="approved",
                    played_at=now - timedelta(hours=2),
                ),
            ]
        )
        await session.commit()


if __name__ == "__main__":
    asyncio.run(seed_demo_data())
    asyncio.run(dispose_engine())
