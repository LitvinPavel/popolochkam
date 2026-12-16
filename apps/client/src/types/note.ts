export type NoteStatus =
  | 'pending_sync'
  | 'uploading'
  | 'queued'
  | 'transcribed'
  | 'structured'
  | 'failed'

export type NoteSource = 'app' | 'shortcuts' | 'watch' | 'telegram'

export type NoteKind = 'task' | 'idea' | 'event' | 'note'

export interface ActionItem {
  id: string
  text: string
  done: boolean
  created_by?: string | null
  created_by_label?: string | null
  completed_by?: string | null
  completed_by_label?: string | null
  updated_at?: string | null
}

export interface AiQuestion {
  id: string
  text: string
  resolved: boolean
}

export interface MergeCandidatePreview {
  id: string
  title: string
  summary: string
  recorded_at: string
  tags: string[]
  action_items: ActionItem[]
  raw_transcript?: string | null
}

export interface Note {
  id: string
  client_id: string
  source: NoteSource
  recorded_at: string
  duration_sec: number | null
  audio_url: string | null
  audio_expired?: boolean
  raw_transcript: string | null
  title: string
  summary: string
  action_items: ActionItem[]
  ai_questions?: AiQuestion[]
  tags: string[]
  kind?: NoteKind
  merge_candidate_note_id?: string | null
  merge_candidate?: MergeCandidatePreview | null
  status: NoteStatus
  due_at?: string | null
  space_id?: string | null
  space_name?: string | null
  created_by?: string | null
  created_by_label?: string | null
  updated_by?: string | null
  updated_by_label?: string | null
  error_message: string | null
  created_at: string
  updated_at: string
}

export type SpaceRole = 'owner' | 'member'

export interface Space {
  id: string
  name: string
  owner_id: string
  ai_routing_hint: string
  role: SpaceRole
  member_count: number
  created_at: string
}

export interface SpaceMember {
  user_id: string
  label: string
  email?: string | null
  role: SpaceRole
  joined_at: string
}

export interface SpaceInvite {
  id: string
  space_id: string
  space_name: string
  token: string
  invite_path: string
  invited_email?: string | null
  created_by: string
  created_by_label: string
  expires_at: string
  used_at?: string | null
  already_member: boolean
}

export interface NoteActivityItem {
  id: string
  note_id: string
  user_id?: string | null
  user_label: string
  action: string
  details: string
  created_at: string
}

export interface SpaceNotification {
  id: string
  note_id: string
  note_title: string
  space_id: string
  space_name: string
  user_id?: string | null
  user_label: string
  action: string
  details: string
  created_at: string
}

export type SyncHealth = 'synced' | 'syncing' | 'offline' | 'pending' | 'error'
