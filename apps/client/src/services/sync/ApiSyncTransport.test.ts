import { describe, expect, it, vi } from 'vitest'
import type { PendingQueueItem } from '@/services/storage/StorageAdapter'
import { ApiSyncTransport, normalizeApiBase } from './ApiSyncTransport'
import { SyncHttpError } from './SyncQueueService'

function makeTextItem(clientId: string): PendingQueueItem {
  return {
    client_id: clientId,
    kind: 'text',
    recorded_at: '2026-11-30T10:00:00.000Z',
    duration_sec: null,
    hint_tag: 'идея',
    source: 'app',
    mime_type: null,
    text: 'Проверить API транспорт',
    attempts: 0,
    next_retry_at: 0,
    last_error: null,
    permanent_error: false,
    created_at: '2026-11-30T10:00:00.000Z'
  }
}

describe('ApiSyncTransport', () => {
  it('normalizes both full origin URLs and relative /api/v1 paths', () => {
    expect(normalizeApiBase('http://localhost:8000/')).toEqual({
      apiBase: 'http://localhost:8000/api/v1',
      originBase: 'http://localhost:8000'
    })
    expect(normalizeApiBase('/api/v1')).toEqual({
      apiBase: '/api/v1',
      originBase: ''
    })
    expect(normalizeApiBase('/api')).toEqual({
      apiBase: '/api/v1',
      originBase: ''
    })
  })

  it('sends Bearer token and maps HTTP errors to SyncHttpError', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: 'Invalid token' }), {
        status: 401,
        headers: { 'Content-Type': 'application/json' }
      })
    )

    const transport = new ApiSyncTransport({
      baseUrl: 'http://localhost:8000',
      token: 'secret-token',
      fetchImpl: fetchMock as unknown as typeof fetch
    })

    await expect(transport.uploadText(makeTextItem('c-1'))).rejects.toBeInstanceOf(SyncHttpError)

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(url).toBe('http://localhost:8000/api/v1/notes/text')
    expect((init.headers as Headers).get('Authorization')).toBe('Bearer secret-token')
  })
})
