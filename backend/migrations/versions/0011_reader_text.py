"""Reader-text poems: text source, edition, source link, fingerprint and the private edition text.

Revision ID: 0011_reader_text
Revises: 0010_users_roles_activity
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0011_reader_text"
down_revision = "0010_users_roles_activity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("poems", sa.Column("text_source", sa.String(), nullable=False, server_default="bundled"))
    op.add_column("poems", sa.Column("edition_name", sa.String(), nullable=True))
    op.add_column("poems", sa.Column("source_link_json", postgresql.JSONB(), nullable=True))
    op.add_column("poems", sa.Column("reader_text_json", postgresql.JSONB(), nullable=True))
    # Private: the editor's copy of a reader-text poem. Never exported.
    op.add_column("poems", sa.Column("edition_text", sa.Text(), nullable=True))


def downgrade() -> None:
    for column in ("edition_text", "reader_text_json", "source_link_json", "edition_name", "text_source"):
        op.drop_column("poems", column)
