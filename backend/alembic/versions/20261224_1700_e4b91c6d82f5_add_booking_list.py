"""Let a bot's owner show us its booking list.

`bookings_url` is read before and after each booking conversation;
`bookings_credential_sealed` is its key, encrypted like the bot's own. Existing
bots have neither, so their tests do not change.

Revision ID: e4b91c6d82f5
Revises: d3a8f05b71c4
Create Date: 2026-12-24 17:00:00+00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e4b91c6d82f5"
down_revision: str | Sequence[str] | None = "d3a8f05b71c4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "bot_integrations"


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(TABLE, sa.Column("bookings_url", sa.String(length=2048), nullable=True))
    op.add_column(TABLE, sa.Column("bookings_credential_sealed", sa.LargeBinary(), nullable=True))
    op.add_column(TABLE, sa.Column("bookings_credential_hint", sa.String(length=8), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column(TABLE, "bookings_credential_hint")
    op.drop_column(TABLE, "bookings_credential_sealed")
    op.drop_column(TABLE, "bookings_url")
