import type { ActionItem, Note } from '@/types/note'
import type { PendingQueueItem, StorageAdapter } from '@/services/storage/StorageAdapter'
import { SyncHttpError, type SyncTransport } from './SyncQueueService'

export interface NotePatchPayload {
  title?: string
  summary?: string
  tags?: string[]
  action_items?: ActionItem[]
  due_at?: string | null
}

export interface UserProfilePayload {
  ai_instructions: string
  ai_instructions_enabled: boolean
}

export interface ApiSyncTransportOptions {
  baseUrl: string
  token?: string
  getToken?: (forceRefresh?: boolean) => Promise<string> | string
  storage?: StorageAdapter
  fetchImpl?: typeof fetch
  timeoutMs?: number
}

export function normalizeApiBase(rawBaseUrl: string): { apiBase: string; originBase: string } {
  const trimmed = rawBaseUrl.trim().replace(/\/+$/, '')
  if (!trimmed) {
    return { apiBase: '', originBase: '' }
  }
  if (trimmed.endsWith('/api/v1')) {
    return {
      apiBase: trimmed,
      originBase: trimmed.slice(0, -'/api/v1'.length)
    }
  }
  if (trimmed === '/api' || trimmed.endsWith('/api')) {
    return {
      apiBase: `${trimmed}/v1`,
      originBase: trimmed.slice(0, -'/api'.length)
    }
  }
  return {
    apiBase: `${trimmed}/api/v1`,
    originBase: trimmed
  }
}

function extFromMime(mimeType: string | null): string {
  if (!mimeType) return 'webm'
  if (mimeType.includes('mp4') || mimeType.includes('m4a')) return 'm4a'
  if (mimeType.includes('ogg')) return 'ogg'
  if (mimeType.includes('wav')) return 'wav'
  if (mimeType.includes('mpeg') || mimeType.includes('mp3')) return 'mp3'
  return 'webm'
}

export class ApiSyncTransport implements SyncTransport {
  private readonly apiBase: string
  private readonly originBase: string
  private readonly token: string
  private readonly getToken?: (forceRefresh?: boolean) => Promise<string> | string
  private readonly storage?: StorageAdapter
  private readonly fetchImpl: typeof fetch
  private readonly timeoutMs: number

  constructor(options: ApiSyncTransportOptions) {
    const normalized = normalizeApiBase(options.baseUrl)
    this.apiBase = normalized.apiBase
    this.originBase = normalized.originBase
    this.token = (options.token ?? '').trim()
    this.getToken = options.getToken
    this.storage = options.storage
    this.fetchImpl = options.fetchImpl ?? fetch.bind(globalThis)
    this.timeoutMs = options.timeoutMs ?? 12_000
  }

  private async getAuthHeaders(forceRefresh = false): Promise<Record<string, string>> {
    const resolvedFromProvider = this.getToken ? (await this.getToken(forceRefresh)).trim() : ''
    const dynamicToken =
      resolvedFromProvider ||
      this.token ||
      (typeof localStorage !== 'undefined' ? localStorage.getItem('popolochkam_api_token') ?? '' : '')
    return dynamicToken ? { Authorization: `Bearer ${dynamicToken}` } : {}
  }

  private async fetchWithTimeout(
    url: string,
    init: RequestInit,
    timeoutMs = this.timeoutMs
  ): Promise<Response> {
    const controller = new AbortController()
    const timer = setTimeout(() => controller.abort(), timeoutMs)
    try {
      return await this.fetchImpl(url, {
        ...init,
        signal: controller.signal
      })
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        throw new Error('Таймаут соединения с сервером')
      }
      throw err
    } finally {
      clearTimeout(timer)
    }
  }

  private async requestJson<T>(
    path: string,
    init: RequestInit = {},
    timeoutMs = this.timeoutMs,
    allowAuthRetry = true
  ): Promise<T> {
    const url = `${this.apiBase}${path}`
    const headers = new Headers(init.headers)
    for (const [k, v] of Object.entries(await this.getAuthHeaders(false))) {
      headers.set(k, v)
    }

    let response = await this.fetchWithTimeout(url, { ...init, headers }, timeoutMs)

    if (response.status === 401 && allowAuthRetry && this.getToken) {
      const refreshedAuthHeaders = await this.getAuthHeaders(true)
      if (Object.keys(refreshedAuthHeaders).length > 0) {
        const refreshedHeaders = new Headers(init.headers)
        for (const [k, v] of Object.entries(refreshedAuthHeaders)) {
          refreshedHeaders.set(k, v)
        }
        response = await this.fetchWithTimeout(url, { ...init, headers: refreshedHeaders }, timeoutMs)
      }
    }

    if (!response.ok) {
      let message = `HTTP ${response.status}`
      try {
        const body = (await response.json()) as { detail?: unknown; message?: unknown }
        if (typeof body.detail === 'string' && body.detail) {
          message = body.detail
        } else if (typeof body.message === 'string' && body.message) {
          message = body.message
        }
      } catch {
        // ignore non-JSON error body
      }
      throw new SyncHttpError(response.status, message)
    }

    if (response.status === 204) {
      return undefined as T
    }
    return (await response.json()) as T
  }

  async uploadAudio(item: PendingQueueItem): Promise<Note> {
    let blob = item.blob
    if (!blob && this.storage) {
      const localRecord = await this.storage.getLocalAudio(item.client_id)
      blob = localRecord?.blob
    }
    if (!blob) {
      throw new SyncHttpError(400, 'Локальный аудиофайл не найден для отправки.')
    }

    const form = new FormData()
    const ext = extFromMime(item.mime_type)
    form.append('file', blob, `${item.client_id}.${ext}`)
    form.append('client_id', item.client_id)
    form.append('recorded_at', item.recorded_at)
    form.append('source', item.source)
    if (item.duration_sec !== null) {
      form.append('duration_sec', String(item.duration_sec))
    }
    if (item.hint_tag) {
      form.append('hint_tag', item.hint_tag)
    }
    form.append('auto_structure', 'false')

    return this.requestJson<Note>(
      '/notes/audio',
      {
        method: 'POST',
        body: form
      },
      35_000
    )
  }

  async uploadText(item: PendingQueueItem): Promise<Note> {
    return this.requestJson<Note>('/notes/text', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({
        client_id: item.client_id,
        text: item.text ?? '',
        recorded_at: item.recorded_at,
        hint_tag: item.hint_tag,
        source: item.source
      })
    }, 35_000)
  }

  async listNotes(limit = 100, offset = 0): Promise<Note[]> {
    return this.requestJson<Note[]>(`/notes?limit=${limit}&offset=${offset}`)
  }

  async getNote(noteId: string): Promise<Note> {
    return this.requestJson<Note>(`/notes/${encodeURIComponent(noteId)}`)
  }

  async updateNote(noteId: string, patch: NotePatchPayload): Promise<Note> {
    return this.requestJson<Note>(`/notes/${encodeURIComponent(noteId)}`, {
      method: 'PATCH',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify(patch)
    })
  }

  async transcribeNote(
    noteId: string,
    blob?: Blob | null,
    mimeType?: string | null
  ): Promise<Note> {
    if (blob) {
      const form = new FormData()
      const ext = extFromMime(mimeType ?? blob.type ?? null)
      form.append('file', blob, `${noteId}.${ext}`)
      return this.requestJson<Note>(
        `/notes/${encodeURIComponent(noteId)}/transcribe`,
        {
          method: 'POST',
          body: form
        },
        60_000
      )
    }
    return this.requestJson<Note>(
      `/notes/${encodeURIComponent(noteId)}/transcribe`,
      { method: 'POST' },
      60_000
    )
  }

  async structureNote(noteId: string, tags?: string[]): Promise<Note> {
    return this.requestJson<Note>(
      `/notes/${encodeURIComponent(noteId)}/structure`,
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json'
        },
        body: JSON.stringify(tags ? { tags } : {})
      },
      35_000
    )
  }

  async reprocessNote(noteId: string, tags?: string[]): Promise<Note> {
    return this.requestJson<Note>(`/notes/${encodeURIComponent(noteId)}/reprocess`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify(tags ? { tags } : {})
    }, 35_000)
  }

  async deleteNote(noteId: string): Promise<void> {
    await this.requestJson<void>(`/notes/${encodeURIComponent(noteId)}`, {
      method: 'DELETE'
    })
  }

  async getProfile(): Promise<UserProfilePayload> {
    return this.requestJson<UserProfilePayload>('/profile')
  }

  async updateProfile(payload: UserProfilePayload): Promise<UserProfilePayload> {
    return this.requestJson<UserProfilePayload>('/profile', {
      method: 'PUT',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify(payload)
    })
  }

  async fetchAudioBlobUrl(audioUrl: string): Promise<string | null> {
    const resolvedUrl =
      audioUrl.startsWith('http://') || audioUrl.startsWith('https://')
        ? audioUrl
        : `${this.originBase}${audioUrl}`

    const response = await this.fetchWithTimeout(resolvedUrl, {
      headers: await this.getAuthHeaders(false)
    })
    if (!response.ok) return null
    const blob = await response.blob()
    return URL.createObjectURL(blob)
  }
}
