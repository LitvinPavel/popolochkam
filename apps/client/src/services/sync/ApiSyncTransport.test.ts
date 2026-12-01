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

  it('uploads text and audio notes and preserves due_at from response', async () => {
    const noteId = '11111111-1111-1111-1111-111111111111'
    const mockNote = {
      id: noteId,
      client_id: 'c-orig',
      source: 'app',
      recorded_at: '2026-11-30T10:00:00.000Z',
      duration_sec: null,
      audio_url: null,
      raw_transcript: 'Созвон завтра в 15:00',
      title: 'Созвон с командой',
      summary: 'Созвон завтра в 15:00',
      action_items: [],
      tags: ['работа'],
      status: 'structured',
      due_at: '2026-12-01T15:00:00+00:00',
      error_message: null,
      created_at: '2026-11-30T10:00:00.000Z',
      updated_at: '2026-11-30T10:05:00.000Z'
    }

    const fetchMock = vi.fn().mockImplementation(() =>
      Promise.resolve(
        new Response(JSON.stringify(mockNote), {
          status: 201,
          headers: { 'Content-Type': 'application/json' }
        })
      )
    )

    const transport = new ApiSyncTransport({
      baseUrl: '/api',
      token: 'token-123',
      fetchImpl: fetchMock as unknown as typeof fetch
    })

    const textRes = await transport.uploadText(makeTextItem('c-1'))
    expect(textRes.id).toBe(noteId)
    expect(textRes.due_at).toBe('2026-12-01T15:00:00+00:00')

    const [, textInit] = fetchMock.mock.calls[0] as [string, RequestInit]
    const parsedBody = JSON.parse(textInit.body as string) as Record<string, unknown>
    expect(parsedBody.text).toBe('Проверить API транспорт')
    expect(parsedBody).not.toHaveProperty('target_note_id')

    const audioItem: PendingQueueItem = {
      ...makeTextItem('c-2'),
      kind: 'audio',
      mime_type: 'audio/webm',
      text: null,
      blob: new Blob(['AUDIO'], { type: 'audio/webm' })
    }
    const audioRes = await transport.uploadAudio(audioItem)
    expect(audioRes.id).toBe(noteId)

    const [, audioInit] = fetchMock.mock.calls[1] as [string, RequestInit]
    const formData = audioInit.body as FormData
    expect(formData.get('client_id')).toBe('c-2')
    expect(formData.get('target_note_id')).toBeNull()
  })
})
