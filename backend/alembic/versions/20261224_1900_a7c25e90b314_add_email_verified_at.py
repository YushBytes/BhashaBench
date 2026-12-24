"""Record when an account's email address was confirmed.

Existing accounts stay unconfirmed. That changes nothing for them unless the
site can send email, and then Settings offers them the link.

Revision ID: a7c25e90b314
Revises: e4b91c6d82f5
Create Date: 2026-12-24 19:00:00+00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a7c25e90b314"
down_revision: str | Sequence[str] | None = "e4b91c6d82f5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "users", sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("users", "email_verified_at")
