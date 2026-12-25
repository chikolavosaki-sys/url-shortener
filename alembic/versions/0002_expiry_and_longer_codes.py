"""add expires_at and allow 30-character codes"""

import sqlalchemy as sa

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("urls", sa.Column("expires_at", sa.DateTime(timezone=True)))
    op.alter_column("urls", "short_code", type_=sa.String(30))


def downgrade() -> None:
    # Fails if any code is longer than 10 characters, rather than cutting it.
    op.alter_column("urls", "short_code", type_=sa.String(10))
    op.drop_column("urls", "expires_at")
