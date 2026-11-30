import 'fake-indexeddb/auto'
import { describe, expect, it } from 'vitest'
import { WebStorageAdapter } from './WebStorageAdapter'
import type { PendingQueueItem } from './StorageAdapter'
import type { Note } from '@/types/note'

function makeQueueItem(clientId: string, createdAt: string): PendingQueueItem {
  return {
    client_id: clientId,
    kind: 'text',
    recorded_at: createdAt,
    duration_sec: null,
    hint_tag: 'идея',
    source: 'app',
    mime_type: null,
    text: 'Тестовая мысль',
    attempts: 0,
    next_retry_at: 0,
    last_error: null,
    permanent_error: false,
    created_at: createdAt
  }
}

function makeNote(id: string, recordedAt: string): Note {
  return {
    id,
    client_id: `c-${id}`,
    source: 'app',
    recorded_at: recordedAt,
    duration_sec: 12,
    audio_url: `idb://c-${id}`,
    raw_transcript: 'Расшифровка',
    title: `Заметка ${id}`,
    summary: 'Краткая выжимка',
    action_items: [{ id: 'a-1', text: 'Сделать шаг', done: false }],
    ai_questions: [{ id: 'q-1', text: 'Уточнить деталь?', resolved: false }],
    tags: ['идея'],
    status: 'structured',
    error_message: null,
    created_at: recordedAt,
    updated_at: recordedAt
  }
}

describe('WebStorageAdapter', () => {
  it('stores, sorts, updates and removes queue items in IndexedDB', async () => {
    const storage = new WebStorageAdapter(`test-db-queue-${Math.random()}`)
    const older = makeQueueItem('c-1', '2026-11-30T08:00:00.000Z')
    const newer = makeQueueItem('c-2', '2026-11-30T09:00:00.000Z')

    await storage.enqueue(newer)
    await storage.enqueue(older)

    const list = await storage.getQueue()
    expect(list.map((i) => i.client_id)).toEqual(['c-1', 'c-2'])

    await storage.updateQueueItem({ ...older, attempts: 2, last_error: 'timeout' })
    const updated = await storage.getQueue()
    expect(updated[0]?.attempts).toBe(2)
    expect(updated[0]?.last_error).toBe('timeout')

    await storage.removeQueueItem('c-1')
    const afterDelete = await storage.getQueue()
    expect(afterDelete.map((i) => i.client_id)).toEqual(['c-2'])
  })

  it('caches notes sorted by recorded_at descending and supports upsert/delete', async () => {
    const storage = new WebStorageAdapter(`test-db-notes-${Math.random()}`)
    const n1 = makeNote('1', '2026-11-30T08:00:00.000Z')
    const n2 = makeNote('2', '2026-11-30T10:00:00.000Z')

    await storage.saveCachedNotes([n1, n2])
    const cached = await storage.getCachedNotes()
    expect(cached.map((n) => n.id)).toEqual(['2', '1'])

    await storage.upsertCachedNote({ ...n1, title: 'Обновлённая' })
    const afterUpsert = await storage.getCachedNotes()
    expect(afterUpsert.find((n) => n.id === '1')?.title).toBe('Обновлённая')

    await storage.deleteCachedNote('2')
    const afterDelete = await storage.getCachedNotes()
    expect(afterDelete.map((n) => n.id)).toEqual(['1'])
  })

  it('stores and retrieves local audio blobs', async () => {
    const storage = new WebStorageAdapter(`test-db-audio-${Math.random()}`)
    const blob = new Blob(['mock-audio-bytes'], { type: 'audio/webm' })

    await storage.saveLocalAudio('c-audio-1', blob, 'audio/webm')
    const loaded = await storage.getLocalAudio('c-audio-1')
    expect(loaded).not.toBeNull()
    expect(loaded?.mime_type).toBe('audio/webm')
    expect(loaded?.blob.size).toBe(blob.size)

    await storage.deleteLocalAudio('c-audio-1')
    expect(await storage.getLocalAudio('c-audio-1')).toBeNull()
  })
})
