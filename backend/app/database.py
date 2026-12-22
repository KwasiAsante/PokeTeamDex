from collections.abc import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings
from app.services.db_state import active_database_url


def make_engine(url: str) -> AsyncEngine:
    # pool_pre_ping: Neon suspends idle compute after 5 min, dropping pooled connections;
    # pre-ping detects and replaces dead connections before a request uses them.
    return create_async_engine(url, echo=False, pool_pre_ping=True)


# The state file picks the database (#559): Neon (DATABASE_URL) unless a
# switch made the local Postgres (LOCAL_DATABASE_URL) the active one.
engine = make_engine(active_database_url(settings))

# Every session comes from this factory (get_db, startup, the catalog and misc
# services import it by reference), so swap_engine() moves them all at once.
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session


async def swap_engine(url: str) -> None:
    """Point every new session at ``url`` (#559). Connects first: an
    unreachable database raises and nothing changes. Sessions already open
    finish on the old engine, which is then disposed of."""
    global engine
    new = make_engine(url)
    try:
        async with new.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:
        await new.dispose()
        raise
    old = engine
    AsyncSessionLocal.configure(bind=new)
    engine = new
    await old.dispose()
