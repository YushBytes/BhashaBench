"""Add `bot_tests`: one automatic test of a connected bot.

One new table, plus a nullable `test_runs.bot_test_id` that existing rows
leave empty. The partial unique index is what allows one running test per bot
whichever server process starts it.

Revision ID: f9e0f1d56bd1
Revises: 59b9983c8f1e
Create Date: 2026-12-23 18:25:49.318895+00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f9e0f1d56bd1"
down_revision: str | Sequence[str] | None = "59b9983c8f1e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "bot_tests",
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("integration_id", sa.UUID(), nullable=True),
        sa.Column("bot_name", sa.String(length=120), nullable=False),
        sa.Column("pack_key", sa.String(length=60), nullable=False),
        sa.Column("pack_version", sa.Integer(), nullable=False),
        sa.Column("languages", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "running",
                "completed",
                "cancelled",
                name="bot_test_status",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(status = 'running') = (finished_at IS NULL)",
            name=op.f("ck_bot_tests_finished_at_matches"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_bot_tests_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["integration_id"],
            ["bot_integrations.id"],
            name=op.f("fk_bot_tests_integration_id_bot_integrations"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_bot_tests_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bot_tests")),
    )
    op.create_index("ix_bot_tests_integration_id", "bot_tests", ["integration_id"], unique=False)
    op.create_index("ix_bot_tests_project_id", "bot_tests", ["project_id"], unique=False)
    op.create_index(
        "uq_bot_tests_running_integration",
        "bot_tests",
        ["integration_id"],
        unique=True,
        postgresql_where=sa.text("status = 'running'"),
    )
    op.add_column("test_runs", sa.Column("bot_test_id", sa.UUID(), nullable=True))
    op.create_index(op.f("ix_test_runs_bot_test_id"), "test_runs", ["bot_test_id"], unique=False)
    op.create_foreign_key(
        op.f("fk_test_runs_bot_test_id_bot_tests"),
        "test_runs",
        "bot_tests",
        ["bot_test_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f("fk_test_runs_bot_test_id_bot_tests"), "test_runs", type_="foreignkey")
    op.drop_index(op.f("ix_test_runs_bot_test_id"), table_name="test_runs")
    op.drop_column("test_runs", "bot_test_id")
    op.drop_index(
        "uq_bot_tests_running_integration",
        table_name="bot_tests",
        postgresql_where=sa.text("status = 'running'"),
    )
    op.drop_index("ix_bot_tests_project_id", table_name="bot_tests")
    op.drop_index("ix_bot_tests_integration_id", table_name="bot_tests")
    op.drop_table("bot_tests")
