"""sync remaining models, note kind, merge candidate, telegram fields, and user context items

Revision ID: 20261214_01
Revises: 20261202_01
Create Date: 2026-12-14

Brings the Alembic schema fully in line with app.models so `alembic upgrade head`
creates the complete current schema from scratch without relying on runtime
create_all / ALTER TABLE hooks.
"""

from alembic import context, op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261214_01"
down_revision = "20261202_01"
branch_labels = None
depends_on = None


def _table_names() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _column_names(table_name: str) -> set[str]:
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns(table_name)}


def _index_names(table_name: str) -> set[str]:
    return {index["name"] for index in sa.inspect(op.get_bind()).get_indexes(table_name)}


def _create_users_table() -> None:
    op.create_table(
        "users",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.func.gen_random_uuid(),
        ),
        sa.Column("email", sa.String(length=255), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("token_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)


def _create_user_context_items_table() -> None:
    op.create_table(
        "user_context_items",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.func.gen_random_uuid(),
        ),
        sa.Column("user_id", sa.String(length=64), nullable=True),
        sa.Column(
            "space_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("spaces.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("category", sa.String(length=32), nullable=False, server_default="topic"),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "keywords",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "source_note_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("notes.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_user_context_items_user_id", "user_context_items", ["user_id"], unique=False)
    op.create_index("ix_user_context_items_space_id", "user_context_items", ["space_id"], unique=False)


def upgrade() -> None:
    if context.is_offline_mode():
        _create_users_table()
        op.add_column(
            "notes",
            sa.Column("kind", sa.String(length=16), nullable=False, server_default="note"),
        )
        op.create_index("ix_notes_kind", "notes", ["kind"], unique=False)
        op.add_column(
            "notes",
            sa.Column("merge_candidate_note_id", postgresql.UUID(as_uuid=True), nullable=True),
        )
        op.create_index(
            "ix_notes_merge_candidate_note_id",
            "notes",
            ["merge_candidate_note_id"],
            unique=False,
        )
        op.add_column("user_profiles", sa.Column("telegram_chat_id", sa.String(length=64), nullable=True))
        op.add_column("user_profiles", sa.Column("telegram_link_token", sa.String(length=64), nullable=True))
        op.create_index(
            "ix_user_profiles_telegram_chat_id",
            "user_profiles",
            ["telegram_chat_id"],
            unique=True,
        )
        op.create_index(
            "ix_user_profiles_telegram_link_token",
            "user_profiles",
            ["telegram_link_token"],
            unique=True,
        )
        _create_user_context_items_table()
        return

    table_names = _table_names()

    if "users" not in table_names:
        _create_users_table()
    else:
        user_cols = _column_names("users")
        if "token_version" not in user_cols:
            op.add_column(
                "users",
                sa.Column("token_version", sa.Integer(), nullable=False, server_default="1"),
            )

    if "notes" in table_names:
        note_cols = _column_names("notes")
        if "kind" not in note_cols:
            op.add_column(
                "notes",
                sa.Column("kind", sa.String(length=16), nullable=False, server_default="note"),
            )
        if "merge_candidate_note_id" not in note_cols:
            op.add_column(
                "notes",
                sa.Column("merge_candidate_note_id", postgresql.UUID(as_uuid=True), nullable=True),
            )
        note_indexes = _index_names("notes")
        if "ix_notes_kind" not in note_indexes:
            op.create_index("ix_notes_kind", "notes", ["kind"], unique=False)
        if "ix_notes_merge_candidate_note_id" not in note_indexes:
            op.create_index(
                "ix_notes_merge_candidate_note_id",
                "notes",
                ["merge_candidate_note_id"],
                unique=False,
            )

    if "user_profiles" in table_names:
        profile_cols = _column_names("user_profiles")
        if "telegram_chat_id" not in profile_cols:
            op.add_column(
                "user_profiles",
                sa.Column("telegram_chat_id", sa.String(length=64), nullable=True),
            )
        if "telegram_link_token" not in profile_cols:
            op.add_column(
                "user_profiles",
                sa.Column("telegram_link_token", sa.String(length=64), nullable=True),
            )
        profile_indexes = _index_names("user_profiles")
        if (
            "ix_user_profiles_telegram_chat_id" not in profile_indexes
            and "ix_user_profiles_tg_chat" not in profile_indexes
        ):
            op.create_index(
                "ix_user_profiles_telegram_chat_id",
                "user_profiles",
                ["telegram_chat_id"],
                unique=True,
            )
        if (
            "ix_user_profiles_telegram_link_token" not in profile_indexes
            and "ix_user_profiles_tg_token" not in profile_indexes
        ):
            op.create_index(
                "ix_user_profiles_telegram_link_token",
                "user_profiles",
                ["telegram_link_token"],
                unique=True,
            )

    if "user_context_items" not in table_names:
        _create_user_context_items_table()


def downgrade() -> None:
    if context.is_offline_mode():
        op.drop_table("user_context_items")
        op.drop_index("ix_user_profiles_telegram_link_token", table_name="user_profiles")
        op.drop_index("ix_user_profiles_telegram_chat_id", table_name="user_profiles")
        op.drop_column("user_profiles", "telegram_link_token")
        op.drop_column("user_profiles", "telegram_chat_id")
        op.drop_index("ix_notes_merge_candidate_note_id", table_name="notes")
        op.drop_index("ix_notes_kind", table_name="notes")
        op.drop_column("notes", "merge_candidate_note_id")
        op.drop_column("notes", "kind")
        op.drop_table("users")
        return

    table_names = _table_names()
    if "user_context_items" in table_names:
        op.drop_table("user_context_items")

    if "user_profiles" in table_names:
        profile_indexes = _index_names("user_profiles")
        for idx in ("ix_user_profiles_telegram_link_token", "ix_user_profiles_tg_token",
                    "ix_user_profiles_telegram_chat_id", "ix_user_profiles_tg_chat"):
            if idx in profile_indexes:
                op.drop_index(idx, table_name="user_profiles")
        profile_cols = _column_names("user_profiles")
        if "telegram_link_token" in profile_cols:
            op.drop_column("user_profiles", "telegram_link_token")
        if "telegram_chat_id" in profile_cols:
            op.drop_column("user_profiles", "telegram_chat_id")

    if "notes" in table_names:
        note_indexes = _index_names("notes")
        for idx in ("ix_notes_merge_candidate_note_id", "ix_notes_kind"):
            if idx in note_indexes:
                op.drop_index(idx, table_name="notes")
        note_cols = _column_names("notes")
        if "merge_candidate_note_id" in note_cols:
            op.drop_column("notes", "merge_candidate_note_id")
        if "kind" in note_cols:
            op.drop_column("notes", "kind")

    if "users" in table_names:
        op.drop_table("users")
