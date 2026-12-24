"""Let a bot's owner say what it should answer.

`facts` holds up to five questions with their right answers; "Test my bot"
asks each one. Existing bots have none, so their tests do not change.

Revision ID: d3a8f05b71c4
Revises: c7d14e9a2b60
Create Date: 2026-12-24 15:00:00+00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d3a8f05b71c4"
down_revision: str | Sequence[str] | None = "c7d14e9a2b60"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "bot_integrations",
        sa.Column(
            "facts",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("bot_integrations", "facts")
