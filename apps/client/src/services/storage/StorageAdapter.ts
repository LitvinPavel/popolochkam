import type { Note, NoteSource } from '@/types/note'

export interface PendingQueueItem {
  client_id: string
  kind: 'audio' | 'text'
  recorded_at: string
  duration_sec: number | null
  hint_tag: string | null
  source: NoteSource
  mime_type: string | null
  text: string | null
  blob?: Blob
  target_note_id?: string | null
  mode?: 'create' | 'append'
  attempts: number
  next_retry_at: number
  last_error: string | null
  permanent_error: boolean
  created_at: string
}

export interface StorageAdapter {
  enqueue(item: PendingQueueItem): Promise<void>
  getQueue(): Promise<PendingQueueItem[]>
  updateQueueItem(item: PendingQueueItem): Promise<void>
  removeQueueItem(clientId: string): Promise<void>

  getCachedNotes(): Promise<Note[]>
  saveCachedNotes(notes: Note[]): Promise<void>
  upsertCachedNote(note: Note): Promise<void>
  deleteCachedNote(noteId: string): Promise<void>

  saveLocalAudio(clientId: string, blob: Blob, mimeType: string): Promise<void>
  getLocalAudio(clientId: string): Promise<{ blob: Blob; mime_type: string } | null>
  deleteLocalAudio(clientId: string): Promise<void>

  getMeta<T = unknown>(key: string): Promise<T | null>
  setMeta<T = unknown>(key: string, value: T): Promise<void>
}
