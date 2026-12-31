"""Let an owner describe a bot, and keep the tests written for it.

`bot_integrations.profile` is what the owner approved, `profile_draft` what
the AI proposed. `bot_test_plans` holds the tests written from the profile and
`bot_tests.plan_id` says which of them a test ran; `retest_of` says which earlier
test it repeats. All are empty for existing
bots and tests, so nothing already stored changes.

Revision ID: b8d36fa1c427
Revises: a7c25e90b314
Create Date: 2026-12-31 12:00:00+00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b8d36fa1c427"
down_revision: str | Sequence[str] | None = "a7c25e90b314"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    for name in ("profile", "profile_draft"):
        op.add_column("bot_integrations", sa.Column(name, postgresql.JSONB(), nullable=True))
    op.create_table(
        "bot_test_plans",
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("integration_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "writing",
                "ready",
                "failed",
                name="bot_test_plan_status",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("problem", sa.String(length=300), nullable=True),
        sa.Column("asked", postgresql.JSONB(), nullable=False),
        sa.Column(
            "items", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False
        ),
        sa.Column("created_by", sa.UUID(), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_bot_test_plans_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["integration_id"],
            ["bot_integrations.id"],
            name=op.f("fk_bot_test_plans_integration_id_bot_integrations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_bot_test_plans_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bot_test_plans")),
    )
    op.create_index("ix_bot_test_plans_integration_id", "bot_test_plans", ["integration_id"])
    op.add_column("bot_tests", sa.Column("plan_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        op.f("fk_bot_tests_plan_id_bot_test_plans"),
        "bot_tests",
        "bot_test_plans",
        ["plan_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.add_column("bot_tests", sa.Column("retest_of", sa.UUID(), nullable=True))
    op.create_foreign_key(
        op.f("fk_bot_tests_retest_of_bot_tests"),
        "bot_tests",
        "bot_tests",
        ["retest_of"],
        ["id"],
        ondelete="SET NULL",
    )
    op.add_column(
        "bot_tests",
        sa.Column(
            "condition",
            sa.Enum(
                "clean",
                "phone_line",
                "noisy_line",
                "fast_speech",
                "slow_speech",
                name="bot_test_condition",
                native_enum=False,
                create_constraint=True,
            ),
            server_default="clean",
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("bot_tests", "condition")
    op.drop_constraint(op.f("fk_bot_tests_retest_of_bot_tests"), "bot_tests", type_="foreignkey")
    op.drop_column("bot_tests", "retest_of")
    op.drop_constraint(op.f("fk_bot_tests_plan_id_bot_test_plans"), "bot_tests", type_="foreignkey")
    op.drop_column("bot_tests", "plan_id")
    op.drop_table("bot_test_plans")
    for name in ("profile_draft", "profile"):
        op.drop_column("bot_integrations", name)
