"""Alembic setup: uses the app's own engine, so DATABASE_URL lives in one place."""

import app.models.url  # noqa: F401  (registers the table on Base.metadata)
from alembic import context
from app.database import Base, engine

if context.is_offline_mode():
    raise SystemExit("Offline mode is not supported; run against a database.")

with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
