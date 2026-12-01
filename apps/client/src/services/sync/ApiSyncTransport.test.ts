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

  it('refreshes token on 401 and retries request once', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: 'Expired' }), {
          status: 401,
          headers: { 'Content-Type': 'application/json' }
        })
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            id: 'srv-1',
            client_id: 'c-2',
            source: 'app',
            recorded_at: '2026-11-30T10:00:00.000Z',
            duration_sec: null,
            audio_url: null,
            raw_transcript: 'Проверить API транспорт',
            title: 'Заметка',
            summary: '',
            action_items: [],
            ai_questions: [],
            tags: ['идея'],
            status: 'queued',
            error_message: null,
            created_at: '2026-11-30T10:00:00.000Z',
            updated_at: '2026-11-30T10:00:00.000Z'
          }),
          { status: 201, headers: { 'Content-Type': 'application/json' } }
        )
      )

    const getToken = vi.fn(async (forceRefresh?: boolean) =>
      forceRefresh ? 'fresh-token' : 'stale-token'
    )

    const transport = new ApiSyncTransport({
      baseUrl: '/api/v1',
      getToken,
      fetchImpl: fetchMock as unknown as typeof fetch
    })

    const note = await transport.uploadText(makeTextItem('c-2'))
    expect(note.id).toBe('srv-1')
    expect(getToken).toHaveBeenNthCalledWith(1, false)
    expect(getToken).toHaveBeenNthCalledWith(2, true)
    expect((fetchMock.mock.calls[1][1]?.headers as Headers).get('Authorization')).toBe(
      'Bearer fresh-token'
    )
  })

  it('propagates network error during token refresh instead of throwing permanent 401', async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: 'Expired' }), {
        status: 401,
        headers: { 'Content-Type': 'application/json' }
      })
    )

    const getToken = vi.fn(async (forceRefresh?: boolean) => {
      if (forceRefresh) {
        throw new Error('Таймаут запроса авторизации. Проверьте соединение.')
      }
      return 'stale-token'
    })

    const transport = new ApiSyncTransport({
      baseUrl: '/api/v1',
      getToken,
      fetchImpl: fetchMock as unknown as typeof fetch
    })

    await expect(transport.uploadText(makeTextItem('c-3'))).rejects.toThrow(
      'Таймаут запроса авторизации'
    )
  })

  it('maps AbortError to readable timeout message', async () => {
    const fetchMock = vi.fn().mockRejectedValue(new DOMException('Aborted', 'AbortError'))

    const transport = new ApiSyncTransport({
      baseUrl: '/api/v1',
      token: 'secret-token',
      timeoutMs: 50,
      fetchImpl: fetchMock as unknown as typeof fetch
    })

    await expect(transport.uploadText(makeTextItem('c-4'))).rejects.toThrow(
      'Таймаут соединения с сервером'
    )
  })
})
