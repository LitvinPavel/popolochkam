'''create notes table'''

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20231130_01"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "notes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("client_id", sa.String(length=64), nullable=False, unique=True),
        sa.Column("source", sa.String(length=16), nullable=False, server_default="app"),
        sa.Column("recorded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("duration_sec", sa.Integer, nullable=True),
        sa.Column("audio_path", sa.String, nullable=True),
        sa.Column("raw_transcript", sa.Text, nullable=True),
        sa.Column("title", sa.String(length=255), nullable=False, server_default="Новая заметка"),
        sa.Column("summary", sa.Text, nullable=False, server_default=""),
        sa.Column("action_items", postgresql.JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("ai_questions", postgresql.JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("tags", postgresql.JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("status", sa.String(length=24), nullable=False, server_default=sa.text("'queued'")),
        sa.Column("error_message", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade():
    op.drop_table("notes")
