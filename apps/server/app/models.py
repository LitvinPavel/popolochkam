from enum import Enum
import uuid

from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text, func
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
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Note(Base):
    __tablename__ = "notes"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid())
    user_id = Column(String(64), nullable=True, index=True)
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
    status = Column(String(24), nullable=False, server_default="queued", index=True)
    due_at = Column(DateTime(timezone=True), nullable=True, index=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class UserProfile(Base):
    __tablename__ = "user_profiles"

    user_id = Column(String(64), primary_key=True)
    ai_instructions = Column(Text, nullable=False, default="", server_default="")
    ai_instructions_enabled = Column(Boolean, nullable=False, default=True, server_default="true")
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
