"""add note user scoping and user profiles

Revision ID: 20261202_01
Revises: 20231130_01
Create Date: 2026-12-02

The original notes migration predates per-user scoping. This revision brings the
database schema in line with app.models: notes.user_id / notes.due_at (with
indexes) and the user_profiles table. All operations are guarded so the
migration can safely run against databases that were partially initialized by
the FastAPI startup hook.
"""

from alembic import context, op
import sqlalchemy as sa

revision = "20261202_01"
down_revision = "20231130_01"
branch_labels = None
depends_on = None


def _table_names() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _column_names(table_name: str) -> set[str]:
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns(table_name)}


def _index_names(table_name: str) -> set[str]:
    return {index["name"] for index in sa.inspect(op.get_bind()).get_indexes(table_name)}


def _create_user_profiles_table() -> None:
    op.create_table(
        "user_profiles",
        sa.Column("user_id", sa.String(length=64), primary_key=True),
        sa.Column("ai_instructions", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "ai_instructions_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )


def _create_spaces_tables() -> None:
    op.create_table(
        "spaces",
        sa.Column("id", sa.dialects.postgresql.UUID(), primary_key=True, server_default=sa.func.gen_random_uuid()),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("owner_id", sa.String(length=64), nullable=False, index=True),
        sa.Column("ai_routing_hint", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_table(
        "space_members",
        sa.Column("id", sa.dialects.postgresql.UUID(), primary_key=True, server_default=sa.func.gen_random_uuid()),
        sa.Column("space_id", sa.dialects.postgresql.UUID(), sa.ForeignKey("spaces.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("user_id", sa.String(length=64), nullable=False, index=True),
        sa.Column("role", sa.String(length=16), nullable=False, server_default="member"),
        sa.Column(
            "joined_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("space_id", "user_id", name="uq_space_member"),
    )
    op.create_table(
        "space_invites",
        sa.Column("id", sa.dialects.postgresql.UUID(), primary_key=True, server_default=sa.func.gen_random_uuid()),
        sa.Column("space_id", sa.dialects.postgresql.UUID(), sa.ForeignKey("spaces.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("token", sa.String(length=96), nullable=False, unique=True, index=True),
        sa.Column("invited_email", sa.String(length=255), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_table(
        "note_activity",
        sa.Column("id", sa.dialects.postgresql.UUID(), primary_key=True, server_default=sa.func.gen_random_uuid()),
        sa.Column("note_id", sa.dialects.postgresql.UUID(), sa.ForeignKey("notes.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("user_id", sa.String(length=64), nullable=True, index=True),
        sa.Column("action", sa.String(length=48), nullable=False),
        sa.Column("details", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )


def upgrade() -> None:
    if context.is_offline_mode():
        # Offline mode has no live inspector; emit plain DDL for SQL scripts.
        op.add_column("notes", sa.Column("user_id", sa.String(length=64), nullable=True))
        op.add_column("notes", sa.Column("due_at", sa.DateTime(timezone=True), nullable=True))
        op.create_index("ix_notes_user_id", "notes", ["user_id"], unique=False)
        op.create_index("ix_notes_due_at", "notes", ["due_at"], unique=False)
        op.create_index("ix_notes_status", "notes", ["status"], unique=False)
        op.add_column("notes", sa.Column("space_id", sa.dialects.postgresql.UUID(), nullable=True))
        op.create_index("ix_notes_space_id", "notes", ["space_id"], unique=False)
        op.add_column("notes", sa.Column("created_by", sa.String(length=64), nullable=True))
        op.create_index("ix_notes_created_by", "notes", ["created_by"], unique=False)
        op.add_column("notes", sa.Column("updated_by", sa.String(length=64), nullable=True))
        _create_user_profiles_table()
        _create_spaces_tables()
        return

    table_names = _table_names()
    if "notes" not in table_names:
        raise RuntimeError("notes table is missing; run the base migration first")

    columns = _column_names("notes")
    if "user_id" not in columns:
        op.add_column("notes", sa.Column("user_id", sa.String(length=64), nullable=True))
    if "due_at" not in columns:
        op.add_column("notes", sa.Column("due_at", sa.DateTime(timezone=True), nullable=True))
    if "space_id" not in columns:
        op.add_column("notes", sa.Column("space_id", sa.dialects.postgresql.UUID(), nullable=True))
    if "created_by" not in columns:
        op.add_column("notes", sa.Column("created_by", sa.String(length=64), nullable=True))
    if "updated_by" not in columns:
        op.add_column("notes", sa.Column("updated_by", sa.String(length=64), nullable=True))

    indexes = _index_names("notes")
    if "ix_notes_user_id" not in indexes:
        op.create_index("ix_notes_user_id", "notes", ["user_id"], unique=False)
    if "ix_notes_due_at" not in indexes:
        op.create_index("ix_notes_due_at", "notes", ["due_at"], unique=False)
    if "ix_notes_status" not in indexes:
        op.create_index("ix_notes_status", "notes", ["status"], unique=False)
    if "ix_notes_space_id" not in indexes:
        op.create_index("ix_notes_space_id", "notes", ["space_id"], unique=False)
    if "ix_notes_created_by" not in indexes:
        op.create_index("ix_notes_created_by", "notes", ["created_by"], unique=False)

    if "user_profiles" not in table_names:
        _create_user_profiles_table()
    if "spaces" not in table_names:
        _create_spaces_tables()


def downgrade() -> None:
    if context.is_offline_mode():
        op.drop_table("note_activity")
        op.drop_table("space_invites")
        op.drop_table("space_members")
        op.drop_table("spaces")
        op.drop_table("user_profiles")
        for index_name in ("ix_notes_status", "ix_notes_due_at", "ix_notes_user_id", "ix_notes_space_id", "ix_notes_created_by"):
            op.drop_index(index_name, table_name="notes")
        op.drop_column("notes", "updated_by")
        op.drop_column("notes", "created_by")
        op.drop_column("notes", "space_id")
        op.drop_column("notes", "due_at")
        op.drop_column("notes", "user_id")
        return

    table_names = _table_names()
    if "note_activity" in table_names:
        op.drop_table("note_activity")
    if "space_invites" in table_names:
        op.drop_table("space_invites")
    if "space_members" in table_names:
        op.drop_table("space_members")
    if "spaces" in table_names:
        op.drop_table("spaces")
    if "user_profiles" in table_names:
        op.drop_table("user_profiles")

    if "notes" in table_names:
        indexes = _index_names("notes")
        for index_name in ("ix_notes_status", "ix_notes_due_at", "ix_notes_user_id", "ix_notes_space_id", "ix_notes_created_by"):
            if index_name in indexes:
                op.drop_index(index_name, table_name="notes")

        columns = _column_names("notes")
        if "updated_by" in columns:
            op.drop_column("notes", "updated_by")
        if "created_by" in columns:
            op.drop_column("notes", "created_by")
        if "space_id" in columns:
            op.drop_column("notes", "space_id")
        if "due_at" in columns:
            op.drop_column("notes", "due_at")
        if "user_id" in columns:
            op.drop_column("notes", "user_id")
