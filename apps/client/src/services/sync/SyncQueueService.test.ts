import 'fake-indexeddb/auto'
import { describe, expect, it, vi } from 'vitest'
import { WebStorageAdapter } from '@/services/storage/WebStorageAdapter'
import type { PendingQueueItem } from '@/services/storage/StorageAdapter'
import type { Note } from '@/types/note'
import {
  SyncHttpError,
  SyncQueueService,
  computeBackoffMs,
  type SyncTransport
} from './SyncQueueService'

function makeItem(clientId: string, kind: 'audio' | 'text' = 'text'): PendingQueueItem {
  return {
    client_id: clientId,
    kind,
    recorded_at: '2026-11-30T10:00:00.000Z',
    duration_sec: kind === 'audio' ? 15 : null,
    hint_tag: null,
    source: 'app',
    mime_type: kind === 'audio' ? 'audio/webm' : null,
    text: kind === 'text' ? 'Идея для теста' : null,
    attempts: 0,
    next_retry_at: 0,
    last_error: null,
    permanent_error: false,
    created_at: '2026-11-30T10:00:00.000Z'
  }
}

function makeServerNote(clientId: string): Note {
  return {
    id: `srv-${clientId}`,
    client_id: clientId,
    source: 'app',
    recorded_at: '2026-11-30T10:00:00.000Z',
    duration_sec: null,
    audio_url: null,
    raw_transcript: 'Идея для теста',
    title: 'Идея для теста',
    summary: 'Идея для теста',
    action_items: [],
    tags: [],
    status: 'structured',
    error_message: null,
    created_at: '2026-11-30T10:00:00.000Z',
    updated_at: '2026-11-30T10:00:01.000Z'
  }
}

describe('SyncQueueService', () => {
  it('computes exponential backoff bounded by maxDelayMs', () => {
    expect(computeBackoffMs(1, 2000, 30_000)).toBe(2000)
    expect(computeBackoffMs(2, 2000, 30_000)).toBe(4000)
    expect(computeBackoffMs(3, 2000, 30_000)).toBe(8000)
    expect(computeBackoffMs(10, 2000, 30_000)).toBe(30_000)
  })

  it('flushes queued items and clears them on success', async () => {
    const storage = new WebStorageAdapter(`sync-ok-${Math.random()}`)
    await storage.enqueue(makeItem('c-1', 'text'))
    await storage.enqueue(makeItem('c-2', 'audio'))

    const syncedIds: string[] = []
    const transport: SyncTransport = {
      uploadText: vi.fn(async (item) => makeServerNote(item.client_id)),
      uploadAudio: vi.fn(async (item) => makeServerNote(item.client_id))
    }

    const queue = new SyncQueueService(storage, transport, {
      onItemSynced: (clientId) => syncedIds.push(clientId)
    })

    await queue.flush()
    queue.clearScheduledRetry()

    expect(syncedIds).toEqual(['c-1', 'c-2'])
    expect(await storage.getQueue()).toEqual([])
  })

  it('applies backoff on retryable 503 error and skips until next_retry_at', async () => {
    const storage = new WebStorageAdapter(`sync-retry-${Math.random()}`)
    await storage.enqueue(makeItem('c-retry', 'text'))

    let nowMs = 100_000
    const uploadText = vi.fn().mockRejectedValueOnce(new SyncHttpError(503, 'Unavailable'))
    const transport: SyncTransport = {
      uploadText,
      uploadAudio: vi.fn()
    }

    const onItemFailed = vi.fn()
    const queue = new SyncQueueService(
      storage,
      transport,
      { onItemFailed },
      { baseDelayMs: 5000, now: () => nowMs }
    )

    await queue.flush(false)
    queue.clearScheduledRetry()

    expect(onItemFailed).toHaveBeenCalledWith(
      'c-retry',
      'Сервер временно недоступен. Попробуйте через минуту.',
      false
    )
    const [stored] = await storage.getQueue()
    expect(stored?.attempts).toBe(1)
    expect(stored?.permanent_error).toBe(false)
    expect(stored?.next_retry_at).toBe(105_000)

    // До истечения next_retry_at повторный flush(false) не должен дёргать сеть
    nowMs = 102_000
    await queue.flush(false)
    expect(uploadText).toHaveBeenCalledTimes(1)

    // После наступления next_retry_at отправка повторяется
    nowMs = 105_000
    uploadText.mockResolvedValueOnce(makeServerNote('c-retry'))
    await queue.flush(false)
    queue.clearScheduledRetry()
    expect(uploadText).toHaveBeenCalledTimes(2)
    expect(await storage.getQueue()).toEqual([])
  })

  it('stops retrying permanent 401 errors unless forced', async () => {
    const storage = new WebStorageAdapter(`sync-401-${Math.random()}`)
    await storage.enqueue(makeItem('c-auth', 'text'))

    const uploadText = vi.fn().mockRejectedValue(new SyncHttpError(401, 'Invalid token'))
    const onItemFailed = vi.fn()

    const queue = new SyncQueueService(
      storage,
      { uploadText, uploadAudio: vi.fn() },
      { onItemFailed }
    )

    await queue.flush(false)
    expect(onItemFailed).toHaveBeenCalledWith(
      'c-auth',
      'Сессия истекла. Войдите в аккаунт заново.',
      true
    )

    const [stored] = await storage.getQueue()
    expect(stored?.permanent_error).toBe(true)

    await queue.flush(false)
    expect(uploadText).toHaveBeenCalledTimes(1)
  })

  it('preserves audio and pending items on interrupted upload and recovers after restart', async () => {
    const dbName = `sync-restart-${Math.random()}`
    const storageBeforeRestart = new WebStorageAdapter(dbName)
    const audioBlob = new Blob(['voice-bytes'], { type: 'audio/webm' })

    await storageBeforeRestart.saveLocalAudio('c-audio-1', audioBlob, 'audio/webm')
    await storageBeforeRestart.enqueue(makeItem('c-audio-1', 'audio'))
    await storageBeforeRestart.enqueueMutation?.({
      id: 'mut-1',
      note_id: 'srv-existing',
      kind: 'toggle_action',
      action_id: 'a-1',
      done: true,
      attempts: 0,
      next_retry_at: 0,
      last_error: null,
      permanent_error: false,
      created_at: '2026-12-01T10:00:00.000Z'
    })

    const interruptedQueue = new SyncQueueService(storageBeforeRestart, {
      uploadText: vi.fn(),
      uploadAudio: vi.fn().mockRejectedValueOnce(new TypeError('Failed to fetch')),
      applyMutation: vi.fn().mockRejectedValueOnce(new SyncHttpError(503, 'Busy'))
    })
    await interruptedQueue.flush(true)
    interruptedQueue.clearScheduledRetry()

    const storageAfterRestart = new WebStorageAdapter(dbName)
    const pendingQueue = await storageAfterRestart.getQueue()
    const pendingMutations = await storageAfterRestart.getMutations?.()
    const localAudio = await storageAfterRestart.getLocalAudio('c-audio-1')

    expect(pendingQueue).toHaveLength(1)
    expect(pendingQueue[0]?.attempts).toBe(1)
    expect(pendingQueue[0]?.permanent_error).toBe(false)
    expect(pendingMutations).toHaveLength(1)
    expect(localAudio).not.toBeNull()

    const uploadAudio = vi.fn(async (item: PendingQueueItem) => makeServerNote(item.client_id))
    const applyMutation = vi.fn(async () => makeServerNote('srv-existing'))
    const recoveredQueue = new SyncQueueService(storageAfterRestart, {
      uploadText: vi.fn(),
      uploadAudio,
      applyMutation
    })

    await recoveredQueue.flush(true)
    recoveredQueue.clearScheduledRetry()

    expect(uploadAudio).toHaveBeenCalledTimes(1)
    expect(applyMutation).toHaveBeenCalledTimes(1)
    expect(await storageAfterRestart.getQueue()).toEqual([])
    expect(await storageAfterRestart.getMutations?.()).toEqual([])
  })
})
