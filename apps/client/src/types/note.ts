export type NoteStatus =
  | 'pending_sync'
  | 'uploading'
  | 'queued'
  | 'transcribed'
  | 'structured'
  | 'failed'

export type NoteSource = 'app' | 'shortcuts' | 'watch' | 'telegram'

export interface ActionItem {
  id: string
  text: string
  done: boolean
}

export interface AiQuestionItem {
  id: string
  text: string
  resolved: boolean
}

export interface Note {
  id: string
  client_id: string
  source: NoteSource
  recorded_at: string
  duration_sec: number | null
  audio_url: string | null
  raw_transcript: string | null
  title: string
  summary: string
  action_items: ActionItem[]
  ai_prompts?: AiQuestionItem[]
  ai_questions: AiQuestionItem[]
  tags: string[]
  status: NoteStatus
  error_message: string | null
  created_at: string
  updated_at: string
}

export interface FlattenedAiQuestion {
  noteId: string
  noteTitle: string
  recordedAt: string
  tags: string[]
  question: AiQuestionItem
}

export type SyncHealth = 'synced' | 'syncing' | 'offline' | 'pending' | 'error'
