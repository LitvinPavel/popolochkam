from enum import Enum
import uuid

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import declarative_base

Base = declarative_base()


class NoteStatus(str, Enum):
    queued = "queued"
    transcribed = "transcribed"
    structured = "structured"
    failed = "failed"


class User(Base):
    __tablename__ = "users"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid())
    email = Column(String(255), nullable=False, unique=True, index=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(32), nullable=False, default="user", server_default="user")
    token_version = Column(Integer, nullable=False, default=1, server_default="1")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Note(Base):
    __tablename__ = "notes"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid())
    user_id = Column(String(64), nullable=True, index=True)
    space_id = Column(UUID(as_uuid=True), ForeignKey("spaces.id", ondelete="CASCADE"), nullable=True, index=True)
    created_by = Column(String(64), nullable=True, index=True)
    updated_by = Column(String(64), nullable=True)
    client_id = Column(String(64), nullable=False, unique=True, index=True)
    source = Column(String(16), nullable=False, server_default="app")
    recorded_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    duration_sec = Column(Integer, nullable=True)
    audio_path = Column(String, nullable=True)
    raw_transcript = Column(Text, nullable=True)
    title = Column(String(255), nullable=False, server_default="Новая заметка")
    summary = Column(Text, nullable=False, server_default="")
    action_items = Column(JSONB, nullable=False, default=list, server_default="[]")
    ai_questions = Column(JSONB, nullable=False, default=list, server_default="[]")
    tags = Column(JSONB, nullable=False, default=list, server_default="[]")
    kind = Column(String(16), nullable=False, default="note", server_default="note", index=True)
    merge_candidate_note_id = Column(UUID(as_uuid=True), nullable=True, index=True)
    status = Column(String(24), nullable=False, server_default="queued", index=True)
    due_at = Column(DateTime(timezone=True), nullable=True, index=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class Space(Base):
    __tablename__ = "spaces"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid())
    name = Column(String(120), nullable=False)
    owner_id = Column(String(64), nullable=False, index=True)
    ai_routing_hint = Column(Text, nullable=False, default="", server_default="")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class SpaceMember(Base):
    __tablename__ = "space_members"
    __table_args__ = (UniqueConstraint("space_id", "user_id", name="uq_space_member"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid())
    space_id = Column(UUID(as_uuid=True), ForeignKey("spaces.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    role = Column(String(16), nullable=False, server_default="member")
    joined_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class SpaceInvite(Base):
    __tablename__ = "space_invites"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid())
    space_id = Column(UUID(as_uuid=True), ForeignKey("spaces.id", ondelete="CASCADE"), nullable=False, index=True)
    token = Column(String(96), nullable=False, unique=True, index=True)
    invited_email = Column(String(255), nullable=True)
    created_by = Column(String(64), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class NoteActivity(Base):
    __tablename__ = "note_activity"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid())
    note_id = Column(UUID(as_uuid=True), ForeignKey("notes.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String(64), nullable=True, index=True)
    action = Column(String(48), nullable=False)
    details = Column(Text, nullable=False, default="", server_default="")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class UserProfile(Base):
    __tablename__ = "user_profiles"

    user_id = Column(String(64), primary_key=True)
    ai_instructions = Column(Text, nullable=False, default="", server_default="")
    ai_instructions_enabled = Column(Boolean, nullable=False, default=True, server_default="true")
    telegram_chat_id = Column(String(64), nullable=True, unique=True, index=True)
    telegram_link_token = Column(String(64), nullable=True, unique=True, index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class UserContextItem(Base):
    __tablename__ = "user_context_items"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid())
    user_id = Column(String(64), nullable=True, index=True)
    space_id = Column(UUID(as_uuid=True), ForeignKey("spaces.id", ondelete="CASCADE"), nullable=True, index=True)
    category = Column(String(32), nullable=False, server_default="topic")
    title = Column(String(120), nullable=False)
    summary = Column(Text, nullable=False, default="", server_default="")
    keywords = Column(JSONB, nullable=False, default=list, server_default="[]")
    source_note_id = Column(UUID(as_uuid=True), ForeignKey("notes.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class BrainCategory(Base):
    __tablename__ = "brain_categories"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid())
    user_id = Column(String(64), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    system_prompt = Column(Text, nullable=False, default="", server_default="")
    pinned_doc_ids = Column(JSONB, nullable=False, default=list, server_default="[]")
    rag_scopes = Column(JSONB, nullable=False, default=list, server_default="[]")
    model_override = Column(String(96), nullable=True)
    flags = Column(JSONB, nullable=False, default=dict, server_default="{}")
    sort_order = Column(Integer, nullable=False, default=0, server_default="0")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class BrainSpace(Base):
    __tablename__ = "brain_spaces"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid())
    user_id = Column(String(64), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    description = Column(String(320), nullable=False, default="", server_default="")
    system_prompt = Column(Text, nullable=False, default="", server_default="")
    pinned_doc_ids = Column(JSONB, nullable=False, default=list, server_default="[]")
    rag_scopes = Column(JSONB, nullable=False, default=list, server_default="[]")
    model_override = Column(String(96), nullable=True)
    flags = Column(JSONB, nullable=False, default=dict, server_default="{}")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class BrainThread(Base):
    __tablename__ = "brain_threads"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid())
    user_id = Column(String(64), nullable=False, index=True)
    category_id = Column(
        UUID(as_uuid=True),
        ForeignKey("brain_categories.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    space_id = Column(
        UUID(as_uuid=True),
        ForeignKey("brain_spaces.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    title = Column(String(200), nullable=False, server_default="Новый чат")
    system_prompt = Column(Text, nullable=False, default="", server_default="")
    pinned_doc_ids = Column(JSONB, nullable=False, default=list, server_default="[]")
    rag_scopes = Column(JSONB, nullable=False, default=list, server_default="[]")
    model_override = Column(String(96), nullable=True)
    flags = Column(JSONB, nullable=False, default=dict, server_default="{}")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class BrainMessage(Base):
    __tablename__ = "brain_messages"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid())
    thread_id = Column(
        UUID(as_uuid=True),
        ForeignKey("brain_threads.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role = Column(String(16), nullable=False)
    content = Column(Text, nullable=False)
    meta_json = Column(JSONB, nullable=False, default=dict, server_default="{}")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class BrainMemoryFile(Base):
    __tablename__ = "brain_memory_files"
    __table_args__ = (UniqueConstraint("user_id", "slug", name="uq_brain_memory_user_slug"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid())
    user_id = Column(String(64), nullable=False, index=True)
    slug = Column(String(120), nullable=False)
    title = Column(String(160), nullable=False)
    description = Column(String(320), nullable=False, default="", server_default="")
    content = Column(Text, nullable=False, default="", server_default="")
    is_index = Column(Boolean, nullable=False, default=False, server_default="false")
    drive_file_id = Column(String(128), nullable=True, index=True)
    drive_mime_type = Column(String(128), nullable=True)
    drive_modified_time = Column(DateTime(timezone=True), nullable=True)
    content_hash = Column(String(64), nullable=True)
    last_synced_at = Column(DateTime(timezone=True), nullable=True)
    sync_status = Column(String(24), nullable=False, default="local", server_default="local")
    sync_error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class BrainMemoryBackup(Base):
    __tablename__ = "brain_memory_backups"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid())
    memory_file_id = Column(
        UUID(as_uuid=True),
        ForeignKey("brain_memory_files.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id = Column(String(64), nullable=False, index=True)
    slug = Column(String(120), nullable=False)
    source = Column(String(16), nullable=False, server_default="local")
    content = Column(Text, nullable=False, default="", server_default="")
    content_hash = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class BrainSyncState(Base):
    __tablename__ = "brain_sync_state"

    user_id = Column(String(64), primary_key=True)
    last_sync_at = Column(DateTime(timezone=True), nullable=True)
    last_status = Column(String(24), nullable=False, default="idle", server_default="idle")
    last_error = Column(Text, nullable=True)
    last_summary = Column(JSONB, nullable=False, default=dict, server_default="{}")
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class AiUsageEvent(Base):
    __tablename__ = "ai_usage_events"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid())
    model = Column(String(96), nullable=False, index=True)
    operation = Column(String(32), nullable=False, default="chat", server_default="chat")
    status_code = Column(Integer, nullable=False, default=200, server_default="200")
    prompt_tokens = Column(Integer, nullable=False, default=0, server_default="0")
    output_tokens = Column(Integer, nullable=False, default=0, server_default="0")
    total_tokens = Column(Integer, nullable=False, default=0, server_default="0")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
