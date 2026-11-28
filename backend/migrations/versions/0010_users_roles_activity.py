"""Users and roles, the activity log, and who worked on each guide and Journey version.

Revision ID: 0010_users_roles_activity
Revises: 0009_journey_review_comments
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0010_users_roles_activity"
down_revision = "0009_journey_review_comments"
branch_labels = None
depends_on = None

ATTRIBUTION_TABLES = ("guides", "journeys")


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("email", sa.String(), nullable=False, unique=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("added_by", sa.String(), nullable=True),
    )
    op.create_table(
        "activity_log",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("actor_email", sa.String(), nullable=False),
        sa.Column("actor_name", sa.String(), nullable=False),
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("object_type", sa.String(), nullable=False),
        sa.Column("object_id", sa.String(), nullable=True),
        sa.Column("object_label", sa.String(), nullable=False, server_default=""),
        sa.Column("detail_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.create_index("ix_activity_log_at", "activity_log", ["at"])
    op.create_index("ix_activity_log_object", "activity_log", ["object_type", "object_id"])
    for table in ATTRIBUTION_TABLES:
        op.add_column(table, sa.Column("contributors_json", postgresql.JSONB(), nullable=False,
                                       server_default=sa.text("'[]'::jsonb")))
        op.add_column(table, sa.Column("submitted_by", sa.String(), nullable=True))
        op.add_column(table, sa.Column("approved_by", sa.String(), nullable=True))
        op.add_column(table, sa.Column("published_by", sa.String(), nullable=True))


def downgrade() -> None:
    for table in ATTRIBUTION_TABLES:
        for column in ("published_by", "approved_by", "submitted_by", "contributors_json"):
            op.drop_column(table, column)
    op.drop_index("ix_activity_log_object", table_name="activity_log")
    op.drop_index("ix_activity_log_at", table_name="activity_log")
    op.drop_table("activity_log")
    op.drop_table("users")
