import { describe, expect, it, vi } from 'vitest'
import type { PendingQueueItem } from '@/services/storage/StorageAdapter'
import { ApiSyncTransport, normalizeApiBase } from './ApiSyncTransport'
import { SyncHttpError } from './SyncQueueService'

function makeTextItem(clientId: string, targetNoteId?: string): PendingQueueItem {
  return {
    client_id: clientId,
    kind: 'text',
    recorded_at: '2026-11-30T10:00:00.000Z',
    duration_sec: null,
    hint_tag: 'идея',
    source: 'app',
    mime_type: null,
    text: 'Проверить API транспорт',
    target_note_id: targetNoteId ?? null,
    mode: targetNoteId ? 'append' : 'create',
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

  it('sends target_note_id and mode=append for text and audio append items', async () => {
    const targetId = '11111111-1111-1111-1111-111111111111'
    const mockNote = {
      id: targetId,
      client_id: 'c-orig',
      source: 'app',
      recorded_at: '2026-11-30T10:00:00.000Z',
      duration_sec: null,
      audio_url: null,
      raw_transcript: 'Обновлённый текст',
      title: 'Тестовая заметка',
      summary: 'Обновлённая выжимка',
      action_items: [],
      ai_prompts: [],
      ai_questions: [],
      tags: ['идея'],
      status: 'structured',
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

    const textRes = await transport.uploadText(makeTextItem('c-append-1', targetId))
    expect(textRes.id).toBe(targetId)
    expect(textRes.ai_prompts).toEqual([])

    const [, textInit] = fetchMock.mock.calls[0] as [string, RequestInit]
    const parsedBody = JSON.parse(textInit.body as string) as Record<string, unknown>
    expect(parsedBody.target_note_id).toBe(targetId)
    expect(parsedBody.mode).toBe('append')

    const audioItem: PendingQueueItem = {
      ...makeTextItem('c-append-2', targetId),
      kind: 'audio',
      mime_type: 'audio/webm',
      text: null,
      blob: new Blob(['AUDIO'], { type: 'audio/webm' })
    }
    const audioRes = await transport.uploadAudio(audioItem)
    expect(audioRes.id).toBe(targetId)

    const [, audioInit] = fetchMock.mock.calls[1] as [string, RequestInit]
    const formData = audioInit.body as FormData
    expect(formData.get('target_note_id')).toBe(targetId)
    expect(formData.get('mode')).toBe('append')
  })
})
