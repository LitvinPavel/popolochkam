from datetime import datetime
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

NoteKind = Literal["task", "idea", "event", "note"]


class ActionItemSchema(BaseModel):
    id: str
    text: str
    done: bool = False
    created_by: Optional[str] = None
    created_by_label: Optional[str] = None
    completed_by: Optional[str] = None
    completed_by_label: Optional[str] = None
    updated_at: Optional[datetime] = None


class ActionCreateRequest(BaseModel):
    id: Optional[str] = Field(None, max_length=64)
    text: str = Field(..., min_length=1, max_length=500)


class ActionToggleRequest(BaseModel):
    done: bool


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
    space_id: Optional[UUID] = None
    kind: Optional[NoteKind] = None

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
    audio_expired: bool = False
    raw_transcript: Optional[str] = None
    title: str
    summary: str
    action_items: list[ActionItemSchema] = Field(default_factory=list)
    ai_questions: list[AiQuestionSchema] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    kind: NoteKind = "note"
    merge_candidate_note_id: Optional[UUID] = None
    merge_candidate: Optional["MergeCandidatePreview"] = None
    status: str
    due_at: Optional[datetime] = None
    space_id: Optional[UUID] = None
    space_name: Optional[str] = None
    created_by: Optional[str] = None
    created_by_label: Optional[str] = None
    updated_by: Optional[str] = None
    updated_by_label: Optional[str] = None
    error_message: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class NoteUpdate(BaseModel):
    title: Optional[str] = Field(None, max_length=255)
    summary: Optional[str] = None
    action_items: Optional[list[ActionItemSchema]] = None
    tags: Optional[list[str]] = None
    kind: Optional[NoteKind] = None
    due_at: Optional[datetime] = None
    space_id: Optional[UUID] = None


class MergeCandidatePreview(BaseModel):
    id: UUID
    title: str
    summary: str = ""
    recorded_at: datetime
    tags: list[str] = Field(default_factory=list)
    action_items: list[ActionItemSchema] = Field(default_factory=list)
    raw_transcript: Optional[str] = None


class NoteMergeConfirmRequest(BaseModel):
    target_note_id: Optional[UUID] = None


class NoteReprocessRequest(BaseModel):
    tags: Optional[list[str]] = None


class NoteAppendTextRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=8000)


class NoteActivityRead(BaseModel):
    id: UUID
    note_id: UUID
    user_id: Optional[str] = None
    user_label: str
    action: str
    details: str
    created_at: datetime


class SpaceCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    ai_routing_hint: str = Field("", max_length=1000)


class SpaceUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=120)
    ai_routing_hint: Optional[str] = Field(None, max_length=1000)


class SpaceMemberRead(BaseModel):
    user_id: str
    label: str
    email: Optional[str] = None
    role: str
    joined_at: datetime


class SpaceRead(BaseModel):
    id: UUID
    name: str
    owner_id: str
    ai_routing_hint: str = ""
    role: str
    member_count: int = 1
    created_at: datetime


class SpaceInviteCreate(BaseModel):
    invited_email: Optional[str] = Field(None, max_length=255)
    expires_in_hours: int = Field(168, ge=1, le=720)


class SpaceInviteRead(BaseModel):
    id: UUID
    space_id: UUID
    space_name: str
    token: str
    invite_path: str
    invited_email: Optional[str] = None
    created_by: str
    created_by_label: str
    expires_at: datetime
    used_at: Optional[datetime] = None
    already_member: bool = False


class SpaceNotificationRead(BaseModel):
    id: UUID
    note_id: UUID
    note_title: str
    space_id: UUID
    space_name: str
    user_id: Optional[str] = None
    user_label: str
    action: str
    details: str
    created_at: datetime


class ProfileRead(BaseModel):
    ai_instructions: str = ""
    ai_instructions_enabled: bool = True


class ProfileUpdate(BaseModel):
    ai_instructions: str = Field("", max_length=4000)
    ai_instructions_enabled: bool = True


class UserContextItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    category: str
    title: str
    summary: str
    keywords: list[str] = Field(default_factory=list)
    source_note_id: Optional[UUID] = None
    created_at: datetime
    updated_at: datetime


class UserContextClearResponse(BaseModel):
    deleted_count: int


class NotesAskRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=1000)
    space_id: Optional[UUID] = None


class NoteSourceRef(BaseModel):
    id: UUID
    title: str
    recorded_at: datetime
    snippet: str
    score: float


class NotesAskResponse(BaseModel):
    answer: str
    sources: list[NoteSourceRef] = Field(default_factory=list)
    mode: str = "gigachat"


class NoteSearchHit(BaseModel):
    note: NoteRead
    score: float


class RelatedNoteRef(BaseModel):
    id: UUID
    title: str
    recorded_at: datetime
    snippet: str
    shared_tags: list[str] = Field(default_factory=list)
    open_tasks_count: int = 0
    total_tasks_count: int = 0
    score: float


class DigestTopicCount(BaseModel):
    tag: str
    count: int


class DigestOpenTask(BaseModel):
    note_id: UUID
    note_title: str
    text: str
    recorded_at: datetime


class DigestNoteRef(BaseModel):
    id: UUID
    title: str
    recorded_at: datetime
    snippet: str
    tags: list[str] = Field(default_factory=list)


class WeeklyDigestResponse(BaseModel):
    period_days: int
    period_start: datetime
    period_end: datetime
    total_notes: int
    ideas_count: int
    open_tasks_count: int
    completed_tasks_count: int
    top_topics: list[DigestTopicCount] = Field(default_factory=list)
    open_tasks: list[DigestOpenTask] = Field(default_factory=list)
    highlight_notes: list[DigestNoteRef] = Field(default_factory=list)
    ai_summary: str
    mode: str


class TelegramIntegrationStatus(BaseModel):
    connected: bool
    chat_id_masked: Optional[str] = None
    link_token: Optional[str] = None
    bot_username: Optional[str] = None
