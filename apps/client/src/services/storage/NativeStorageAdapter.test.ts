import { describe, expect, it } from 'vitest'
import type { Note } from '@/types/note'
import {
  NativeStorageAdapter,
  type CapacitorFilesystemPlugin,
  type CapacitorPreferencesPlugin
} from './NativeStorageAdapter'
import type { PendingQueueItem } from './StorageAdapter'

function createInMemoryDeps(): {
  preferences: CapacitorPreferencesPlugin
  filesystem: CapacitorFilesystemPlugin
} {
  const prefs = new Map<string, string>()
  const files = new Map<string, string>()

  return {
    preferences: {
      async get({ key }) {
        return { value: prefs.get(key) ?? null }
      },
      async set({ key, value }) {
        prefs.set(key, value)
      },
      async remove({ key }) {
        prefs.delete(key)
      }
    },
    filesystem: {
      async writeFile({ path, data }) {
        files.set(path, data)
        return { uri: `file://${path}` }
      },
      async readFile({ path }) {
        const data = files.get(path)
        if (data === undefined) throw new Error('File not found')
        return { data }
      },
      async deleteFile({ path }) {
        files.delete(path)
      }
    }
  }
}

describe('NativeStorageAdapter', () => {
  it('stores and rehydrates audio blobs and queue items', async () => {
    const adapter = new NativeStorageAdapter(createInMemoryDeps())
    const blob = new Blob([new Uint8Array([1, 2, 3, 4])], { type: 'audio/mp4' })

    await adapter.saveLocalAudio('c-1', blob, 'audio/mp4')
    const item: PendingQueueItem = {
      client_id: 'c-1',
      kind: 'audio',
      recorded_at: '2026-12-14T10:00:00Z',
      duration_sec: 4,
      hint_tag: 'идея',
      source: 'app',
      mime_type: 'audio/mp4',
      text: null,
      blob,
      attempts: 0,
      next_retry_at: 0,
      last_error: null,
      permanent_error: false,
      created_at: '2026-12-14T10:00:00Z'
    }
    await adapter.enqueue(item)

    const queue = await adapter.getQueue()
    expect(queue).toHaveLength(1)
    expect(queue[0].client_id).toBe('c-1')
    expect(queue[0].blob).toBeInstanceOf(Blob)
    expect(queue[0].blob?.size).toBe(4)

    await adapter.removeQueueItem('c-1')
    await adapter.deleteLocalAudio('c-1')
    expect(await adapter.getQueue()).toHaveLength(0)
    expect(await adapter.getLocalAudio('c-1')).toBeNull()
  })

  it('caches notes, mutations, and meta values', async () => {
    const adapter = new NativeStorageAdapter(createInMemoryDeps())
    const note: Note = {
      id: 'n-1',
      client_id: 'c-1',
      source: 'app',
      recorded_at: '2026-12-14T10:00:00Z',
      duration_sec: null,
      audio_url: null,
      raw_transcript: 'Тест',
      title: 'Тестовая заметка',
      summary: 'Описание',
      action_items: [],
      tags: ['тест'],
      kind: 'note',
      status: 'structured',
      due_at: null,
      error_message: null,
      created_at: '2026-12-14T10:00:00Z',
      updated_at: '2026-12-14T10:00:00Z'
    }

    await adapter.upsertCachedNote(note)
    expect(await adapter.getCachedNotes()).toHaveLength(1)

    await adapter.setMeta('demo_seeded_v1', true)
    expect(await adapter.getMeta<boolean>('demo_seeded_v1')).toBe(true)

    await adapter.deleteCachedNote('n-1')
    expect(await adapter.getCachedNotes()).toHaveLength(0)
  })
})
