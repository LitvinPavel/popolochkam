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

  it('uploads audio with auto_structure=false and supports manual transcribe/structure calls', async () => {
    const noteId = '11111111-1111-1111-1111-111111111111'
    const transcribedNote = {
      id: noteId,
      client_id: 'c-2',
      source: 'app',
      recorded_at: '2026-11-30T10:00:00.000Z',
      duration_sec: 12,
      audio_url: `/api/v1/notes/${noteId}/audio`,
      raw_transcript: 'Созвон завтра в 15:00',
      title: 'Голосовая заметка',
      summary: 'Созвон завтра в 15:00',
      action_items: [],
      tags: [],
      status: 'transcribed',
      due_at: null,
      error_message: null,
      created_at: '2026-11-30T10:00:00.000Z',
      updated_at: '2026-11-30T10:05:00.000Z'
    }

    const fetchMock = vi.fn().mockImplementation(() =>
      Promise.resolve(
        new Response(JSON.stringify(transcribedNote), {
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

    const audioItem: PendingQueueItem = {
      ...makeTextItem('c-2'),
      kind: 'audio',
      mime_type: 'audio/ogg;codecs=opus',
      text: null,
      blob: new Blob(['AUDIO'], { type: 'audio/ogg;codecs=opus' })
    }
    const audioRes = await transport.uploadAudio(audioItem)
    expect(audioRes.status).toBe('transcribed')

    const [, audioInit] = fetchMock.mock.calls[0] as [string, RequestInit]
    const formData = audioInit.body as FormData
    expect(formData.get('auto_structure')).toBe('false')

    await transport.transcribeNote(noteId)
    expect((fetchMock.mock.calls[1] as [string, RequestInit])[0]).toBe(
      `/api/v1/notes/${noteId}/transcribe`
    )

    await transport.structureNote(noteId, ['работа'])
    expect((fetchMock.mock.calls[2] as [string, RequestInit])[0]).toBe(
      `/api/v1/notes/${noteId}/structure`
    )
  })
})
