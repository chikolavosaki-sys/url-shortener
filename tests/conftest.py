"""Tests run against real PostgreSQL and Redis, the same as production.

They use a separate "<name>_test" database and Redis database 15, so your
development data is never touched.
"""

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from alembic import command
from app.core.config import settings

# Must happen before app.database or app.core.redis is imported, because both
# connect using these settings.
_dev_url = make_url(settings.database_url)
TEST_DB = f"{_dev_url.database}_test"
settings.database_url = _dev_url.set(database=TEST_DB).render_as_string(
    hide_password=False
)
settings.redis_url = (
    make_url(settings.redis_url)
    .set(database="15")
    .render_as_string(hide_password=False)
)
settings.base_url = "http://short.test"
settings.rate_limit_per_minute = 0
settings.client_ip_header = None


@pytest.fixture(scope="session", autouse=True)
def database():
    """Create the test database if needed and run the real migrations."""
    admin = create_engine(
        _dev_url.set(database="postgres"), isolation_level="AUTOCOMMIT"
    )
    with admin.connect() as conn:
        exists = conn.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": TEST_DB}
        )
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{TEST_DB}"'))
    admin.dispose()
    command.upgrade(Config("alembic.ini"), "head")


@pytest.fixture(autouse=True)
def clean_state(database, monkeypatch):
    from app.core.redis import redis_client
    from app.database import engine

    with engine.begin() as conn:
        conn.execute(text("TRUNCATE urls RESTART IDENTITY"))
    redis_client.flushdb()
    monkeypatch.setattr("app.core.redis._skip_until", 0.0)


@pytest.fixture
def client():
    from app.main import app

    with TestClient(app, follow_redirects=False) as c:
        yield c


@pytest.fixture
def broken_redis(monkeypatch):
    """Point the app at a port where no Redis is listening."""
    import redis
    from redis.backoff import NoBackoff
    from redis.retry import Retry

    dead = redis.Redis(port=1, retry=Retry(NoBackoff(), 0))
    monkeypatch.setattr("app.core.redis.redis_client", dead)
    monkeypatch.setattr("app.routers.health.redis_client", dead)
