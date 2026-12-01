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
  tags: string[]
  status: NoteStatus
  due_at?: string | null
  error_message: string | null
  created_at: string
  updated_at: string
}

export type SyncHealth = 'synced' | 'syncing' | 'offline' | 'pending' | 'error'
