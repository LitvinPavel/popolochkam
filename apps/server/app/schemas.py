from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ActionItemSchema(BaseModel):
    id: str
    text: str
    done: bool = False


class AiQuestionSchema(BaseModel):
    id: str
    text: str
    resolved: bool = False


class NoteCreateText(BaseModel):
    client_id: str = Field(..., max_length=64)
    text: Optional[str] = None
    raw_transcript: Optional[str] = None
    recorded_at: Optional[datetime] = None
    hint_tag: Optional[str] = Field(None, max_length=64)
    source: str = Field("app", max_length=16)

    @model_validator(mode="after")
    def validate_text_present(self) -> "NoteCreateText":
        content = (self.text or self.raw_transcript or "").strip()
        if not content:
            raise ValueError("Either 'text' or 'raw_transcript' must be non-empty")
        self.text = content
        return self


class NoteRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    client_id: str
    source: str
    recorded_at: datetime
    duration_sec: Optional[int] = None
    audio_url: Optional[str] = None
    raw_transcript: Optional[str] = None
    title: str
    summary: str
    action_items: list[ActionItemSchema] = Field(default_factory=list)
    ai_questions: list[AiQuestionSchema] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    status: str
    due_at: Optional[datetime] = None
    error_message: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class NoteUpdate(BaseModel):
    title: Optional[str] = Field(None, max_length=255)
    summary: Optional[str] = None
    action_items: Optional[list[ActionItemSchema]] = None
    tags: Optional[list[str]] = None
    due_at: Optional[datetime] = None


class NoteReprocessRequest(BaseModel):
    tags: Optional[list[str]] = None


class ProfileRead(BaseModel):
    ai_instructions: str = ""
    ai_instructions_enabled: bool = True


class ProfileUpdate(BaseModel):
    ai_instructions: str = Field("", max_length=4000)
    ai_instructions_enabled: bool = True
