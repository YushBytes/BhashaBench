"""Let a connected bot use its own message format.

A third protocol, `custom`, and the nullable `message_format` that describes
it. Existing bots keep their protocol and hold no format.

Downgrading fails while a `custom` bot exists: the older schema has nowhere to
keep it, and deleting somebody's bot is not a migration's decision.

Revision ID: c7d14e9a2b60
Revises: f9e0f1d56bd1
Create Date: 2026-12-24 12:00:00+00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c7d14e9a2b60"
down_revision: str | Sequence[str] | None = "f9e0f1d56bd1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "bot_integrations"
PROTOCOL = "ck_bot_integrations_bot_integration_protocol"
FORMAT = "ck_bot_integrations_message_format_if_custom"


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        TABLE,
        sa.Column("message_format", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.drop_constraint(op.f(PROTOCOL), TABLE, type_="check")
    op.create_check_constraint(op.f(PROTOCOL), TABLE, "protocol IN ('http', 'ws_voice', 'custom')")
    op.create_check_constraint(
        op.f(FORMAT), TABLE, "(protocol = 'custom') = (message_format IS NOT NULL)"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f(PROTOCOL), TABLE, type_="check")
    op.create_check_constraint(op.f(PROTOCOL), TABLE, "protocol IN ('http', 'ws_voice')")
    op.drop_constraint(op.f(FORMAT), TABLE, type_="check")
    op.drop_column(TABLE, "message_format")
