from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings

engine = create_engine(
    settings.database_url,
    pool_size=10,
    # Check a pooled connection is alive before using it. Serverless databases
    # such as Neon close idle connections when they go to sleep.
    pool_pre_ping=True,
    pool_recycle=3600,
    # Prepared statements can break behind connection poolers like PgBouncer.
    connect_args={"prepare_threshold": None},
)

SessionLocal = sessionmaker(bind=engine, autoflush=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed after."""
    with SessionLocal() as db:
        yield db
