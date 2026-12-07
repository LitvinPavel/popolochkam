import type { Note } from '@/types/note'
import type { PendingMutationItem, PendingQueueItem, StorageAdapter } from './StorageAdapter'

const DB_VERSION = 1
const STORE_QUEUE = 'queue'
const STORE_NOTES = 'notes'
const STORE_AUDIO = 'audio_blobs'
const STORE_META = 'meta'

function reqToPromise<T>(request: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error ?? new Error('IndexedDB request failed'))
  })
}

function txDone(tx: IDBTransaction): Promise<void> {
  return new Promise((resolve, reject) => {
    tx.oncomplete = () => resolve()
    tx.onerror = () => reject(tx.error ?? new Error('IndexedDB transaction failed'))
    tx.onabort = () => reject(tx.error ?? new Error('IndexedDB transaction aborted'))
  })
}

/** Снимает Vue Proxy перед записью в IndexedDB, чтобы избежать DataCloneError. */
function toPlainNote(note: Note): Note {
  return {
    id: note.id,
    client_id: note.client_id,
    source: note.source,
    recorded_at: note.recorded_at,
    duration_sec: note.duration_sec,
    audio_url: note.audio_url,
    raw_transcript: note.raw_transcript,
    title: note.title,
    summary: note.summary,
    action_items: note.action_items.map((a) => ({
      id: a.id,
      text: a.text,
      done: a.done,
      created_by: a.created_by ?? null,
      created_by_label: a.created_by_label ?? null,
      completed_by: a.completed_by ?? null,
      completed_by_label: a.completed_by_label ?? null,
      updated_at: a.updated_at ?? null
    })),
    tags: [...note.tags],
    status: note.status,
    due_at: note.due_at ?? null,
    space_id: note.space_id ?? null,
    space_name: note.space_name ?? null,
    created_by: note.created_by ?? null,
    created_by_label: note.created_by_label ?? null,
    updated_by: note.updated_by ?? null,
    updated_by_label: note.updated_by_label ?? null,
    error_message: note.error_message,
    created_at: note.created_at,
    updated_at: note.updated_at
  }
}

export class WebStorageAdapter implements StorageAdapter {
  private readonly dbName: string
  private dbPromise: Promise<IDBDatabase> | null = null

  constructor(dbName = 'popolochkam-db') {
    this.dbName = dbName
  }

  private openDb(): Promise<IDBDatabase> {
    if (this.dbPromise) return this.dbPromise

    this.dbPromise = new Promise((resolve, reject) => {
      const request = indexedDB.open(this.dbName, DB_VERSION)

      request.onupgradeneeded = () => {
        const db = request.result
        if (!db.objectStoreNames.contains(STORE_QUEUE)) {
          db.createObjectStore(STORE_QUEUE, { keyPath: 'client_id' })
        }
        if (!db.objectStoreNames.contains(STORE_NOTES)) {
          db.createObjectStore(STORE_NOTES, { keyPath: 'id' })
        }
        if (!db.objectStoreNames.contains(STORE_AUDIO)) {
          db.createObjectStore(STORE_AUDIO, { keyPath: 'client_id' })
        }
        if (!db.objectStoreNames.contains(STORE_META)) {
          db.createObjectStore(STORE_META, { keyPath: 'key' })
        }
      }

      request.onsuccess = () => resolve(request.result)
      request.onerror = () => {
        this.dbPromise = null
        reject(request.error ?? new Error('Не удалось открыть IndexedDB'))
      }
    })

    return this.dbPromise
  }

  async enqueue(item: PendingQueueItem): Promise<void> {
    const db = await this.openDb()
    const tx = db.transaction(STORE_QUEUE, 'readwrite')
    tx.objectStore(STORE_QUEUE).put({ ...item })
    await txDone(tx)
  }

  async getQueue(): Promise<PendingQueueItem[]> {
    const db = await this.openDb()
    const tx = db.transaction(STORE_QUEUE, 'readonly')
    const items = await reqToPromise<PendingQueueItem[]>(tx.objectStore(STORE_QUEUE).getAll())
    await txDone(tx)
    return items.sort(
      (a, b) => new Date(a.created_at).getTime() - new Date(b.created_at).getTime()
    )
  }

  async updateQueueItem(item: PendingQueueItem): Promise<void> {
    await this.enqueue(item)
  }

  async removeQueueItem(clientId: string): Promise<void> {
    const db = await this.openDb()
    const tx = db.transaction(STORE_QUEUE, 'readwrite')
    tx.objectStore(STORE_QUEUE).delete(clientId)
    await txDone(tx)
  }

  async getCachedNotes(): Promise<Note[]> {
    const db = await this.openDb()
    const tx = db.transaction(STORE_NOTES, 'readonly')
    const notes = await reqToPromise<Note[]>(tx.objectStore(STORE_NOTES).getAll())
    await txDone(tx)
    return notes.sort(
      (a, b) => new Date(b.recorded_at).getTime() - new Date(a.recorded_at).getTime()
    )
  }

  async saveCachedNotes(notes: Note[]): Promise<void> {
    const db = await this.openDb()
    const tx = db.transaction(STORE_NOTES, 'readwrite')
    const store = tx.objectStore(STORE_NOTES)
    store.clear()
    for (const note of notes) {
      store.put(toPlainNote(note))
    }
    await txDone(tx)
  }

  async upsertCachedNote(note: Note): Promise<void> {
    const db = await this.openDb()
    const tx = db.transaction(STORE_NOTES, 'readwrite')
    tx.objectStore(STORE_NOTES).put(toPlainNote(note))
    await txDone(tx)
  }

  async deleteCachedNote(noteId: string): Promise<void> {
    const db = await this.openDb()
    const tx = db.transaction(STORE_NOTES, 'readwrite')
    tx.objectStore(STORE_NOTES).delete(noteId)
    await txDone(tx)
  }

  async saveLocalAudio(clientId: string, blob: Blob, mimeType: string): Promise<void> {
    const db = await this.openDb()
    const tx = db.transaction(STORE_AUDIO, 'readwrite')
    tx.objectStore(STORE_AUDIO).put({ client_id: clientId, blob, mime_type: mimeType })
    await txDone(tx)
  }

  async getLocalAudio(clientId: string): Promise<{ blob: Blob; mime_type: string } | null> {
    const db = await this.openDb()
    const tx = db.transaction(STORE_AUDIO, 'readonly')
    const row = await reqToPromise<
      { client_id: string; blob: Blob; mime_type: string } | undefined
    >(tx.objectStore(STORE_AUDIO).get(clientId))
    await txDone(tx)
    if (!row) return null
    return { blob: row.blob, mime_type: row.mime_type }
  }

  async deleteLocalAudio(clientId: string): Promise<void> {
    const db = await this.openDb()
    const tx = db.transaction(STORE_AUDIO, 'readwrite')
    tx.objectStore(STORE_AUDIO).delete(clientId)
    await txDone(tx)
  }

  async getMeta<T = unknown>(key: string): Promise<T | null> {
    const db = await this.openDb()
    const tx = db.transaction(STORE_META, 'readonly')
    const row = await reqToPromise<{ key: string; value: T } | undefined>(
      tx.objectStore(STORE_META).get(key)
    )
    await txDone(tx)
    return row ? row.value : null
  }

  async setMeta<T = unknown>(key: string, value: T): Promise<void> {
    const db = await this.openDb()
    const tx = db.transaction(STORE_META, 'readwrite')
    tx.objectStore(STORE_META).put({ key, value })
    await txDone(tx)
  }

  async getMutations(): Promise<PendingMutationItem[]> {
    const list = await this.getMeta<PendingMutationItem[]>('pending_mutations_v1')
    return Array.isArray(list) ? list : []
  }

  async enqueueMutation(item: PendingMutationItem): Promise<void> {
    const list = await this.getMutations()
    // Для toggle_action заменяем предыдущую неотправленную мутацию того же пункта, чтобы не плодить лишние
    const filtered =
      item.kind === 'toggle_action'
        ? list.filter(
            (m) =>
              !(
                m.kind === 'toggle_action' &&
                m.note_id === item.note_id &&
                m.action_id === item.action_id
              )
          )
        : list
    filtered.push({ ...item })
    await this.setMeta('pending_mutations_v1', filtered)
  }

  async updateMutation(item: PendingMutationItem): Promise<void> {
    const list = await this.getMutations()
    const next = list.map((m) => (m.id === item.id ? { ...item } : m))
    await this.setMeta('pending_mutations_v1', next)
  }

  async removeMutation(mutationId: string): Promise<void> {
    const list = await this.getMutations()
    const next = list.filter((m) => m.id !== mutationId)
    await this.setMeta('pending_mutations_v1', next)
  }
}
