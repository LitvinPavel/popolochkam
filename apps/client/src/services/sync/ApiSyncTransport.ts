import type {
  ActionItem,
  Note,
  NoteActivityItem,
  Space,
  SpaceInvite,
  SpaceMember,
  SpaceNotification
} from '@/types/note'
import type {
  PendingMutationItem,
  PendingQueueItem,
  StorageAdapter
} from '@/services/storage/StorageAdapter'
import { humanizeError, humanizeHttpStatus } from '@/utils/errorMessages'
import { SyncHttpError, type SyncTransport } from './SyncQueueService'

export interface NotePatchPayload {
  title?: string
  summary?: string
  tags?: string[]
  kind?: Note['kind']
  action_items?: ActionItem[]
  due_at?: string | null
  space_id?: string | null
}

export interface UserProfilePayload {
  ai_instructions: string
  ai_instructions_enabled: boolean
}

export interface NoteSourceRef {
  id: string
  title: string
  recorded_at: string
  snippet: string
  score: number
}

export interface NotesAskResponse {
  answer: string
  sources: NoteSourceRef[]
  mode: string
}

export interface NoteSearchHit {
  note: Note
  score: number
}

export interface RelatedNoteRef {
  id: string
  title: string
  recorded_at: string
  snippet: string
  shared_tags: string[]
  open_tasks_count: number
  total_tasks_count: number
  score: number
}

export interface DigestTopicCount {
  tag: string
  count: number
}

export interface DigestOpenTask {
  note_id: string
  note_title: string
  text: string
  recorded_at: string
}

export interface DigestNoteRef {
  id: string
  title: string
  recorded_at: string
  snippet: string
  tags: string[]
}

export interface WeeklyDigestResponse {
  period_days: number
  period_start: string
  period_end: string
  total_notes: number
  ideas_count: number
  open_tasks_count: number
  completed_tasks_count: number
  top_topics: DigestTopicCount[]
  open_tasks: DigestOpenTask[]
  highlight_notes: DigestNoteRef[]
  ai_summary: string
  mode: string
}

export interface TelegramIntegrationStatus {
  connected: boolean
  chat_id_masked: string | null
  link_token: string | null
  bot_username: string | null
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
      throw new Error(humanizeError(err, 'Нет связи с сервером. Проверьте подключение к интернету.'))
    } finally {
      clearTimeout(timer)
    }
  }

  private getClientTimezone(): string | null {
    try {
      const tz = Intl.DateTimeFormat().resolvedOptions().timeZone
      return tz && tz.trim() ? tz.trim() : null
    } catch {
      return null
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
    const tz = this.getClientTimezone()
    if (tz && !headers.has('X-Timezone')) {
      headers.set('X-Timezone', tz)
    }

    let response = await this.fetchWithTimeout(url, { ...init, headers }, timeoutMs)

    if (response.status === 401 && allowAuthRetry && this.getToken) {
      const refreshedAuthHeaders = await this.getAuthHeaders(true)
      if (Object.keys(refreshedAuthHeaders).length > 0) {
        const refreshedHeaders = new Headers(init.headers)
        for (const [k, v] of Object.entries(refreshedAuthHeaders)) {
          refreshedHeaders.set(k, v)
        }
        if (tz && !refreshedHeaders.has('X-Timezone')) {
          refreshedHeaders.set('X-Timezone', tz)
        }
        response = await this.fetchWithTimeout(url, { ...init, headers: refreshedHeaders }, timeoutMs)
      }
    }

    if (!response.ok) {
      let rawDetail = ''
      try {
        const body = (await response.json()) as { detail?: unknown; message?: unknown }
        if (typeof body.detail === 'string' && body.detail) {
          rawDetail = body.detail
        } else if (typeof body.message === 'string' && body.message) {
          rawDetail = body.message
        }
      } catch {
        // ignore non-JSON error body
      }
      throw new SyncHttpError(response.status, humanizeHttpStatus(response.status, rawDetail))
    }

    if (response.status === 204) {
      return undefined as T
    }
    try {
      return (await response.json()) as T
    } catch (err) {
      throw new Error(humanizeError(err, 'Сервер вернул некорректный ответ. Попробуйте позже.'))
    }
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
    if (item.space_id) {
      form.append('space_id', item.space_id)
    }
    if (item.kind_hint) {
      form.append('kind', item.kind_hint)
    }
    form.append('auto_structure', 'false')

    return this.requestJson<Note>(
      '/notes/audio',
      {
        method: 'POST',
        body: form
      },
      60_000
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
        source: item.source,
        space_id: item.space_id ?? null,
        kind: item.kind_hint ?? null
      })
    }, 35_000)
  }

  async applyMutation(mutation: PendingMutationItem): Promise<Note> {
    if (mutation.kind === 'toggle_action') {
      return this.toggleNoteAction(
        mutation.note_id,
        mutation.action_id,
        Boolean(mutation.done)
      )
    }
    return this.addNoteAction(
      mutation.note_id,
      mutation.text ?? '',
      mutation.action_id
    )
  }

  async addNoteAction(noteId: string, text: string, id?: string): Promise<Note> {
    return this.requestJson<Note>(`/notes/${encodeURIComponent(noteId)}/actions`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, ...(id ? { id } : {}) })
    })
  }

  async toggleNoteAction(noteId: string, actionId: string, done: boolean): Promise<Note> {
    return this.requestJson<Note>(
      `/notes/${encodeURIComponent(noteId)}/actions/${encodeURIComponent(actionId)}/toggle`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ done })
      }
    )
  }

  async appendNoteText(noteId: string, text: string): Promise<Note> {
    const form = new FormData()
    form.append('text', text)
    return this.requestJson<Note>(
      `/notes/${encodeURIComponent(noteId)}/append`,
      { method: 'POST', body: form },
      35_000
    )
  }

  async appendNoteAudio(
    noteId: string,
    blob: Blob,
    mimeType?: string | null
  ): Promise<Note> {
    const form = new FormData()
    const ext = extFromMime(mimeType ?? blob.type ?? null)
    form.append('file', blob, `append-${noteId}.${ext}`)
    return this.requestJson<Note>(
      `/notes/${encodeURIComponent(noteId)}/append`,
      { method: 'POST', body: form },
      60_000
    )
  }

  async getNoteActivity(noteId: string): Promise<NoteActivityItem[]> {
    return this.requestJson<NoteActivityItem[]>(
      `/notes/${encodeURIComponent(noteId)}/activity`
    )
  }

  async listNotes(limit = 100, offset = 0, spaceId?: string | null): Promise<Note[]> {
    const params = new URLSearchParams({
      limit: String(limit),
      offset: String(offset)
    })
    if (spaceId) {
      params.set('space_id', spaceId)
    }
    return this.requestJson<Note[]>(`/notes?${params.toString()}`)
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

  async confirmNoteMerge(noteId: string, targetNoteId?: string): Promise<Note> {
    return this.requestJson<Note>(`/notes/${encodeURIComponent(noteId)}/merge/confirm`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify(targetNoteId ? { target_note_id: targetNoteId } : {})
    })
  }

  async dismissNoteMerge(noteId: string): Promise<Note> {
    return this.requestJson<Note>(`/notes/${encodeURIComponent(noteId)}/merge/dismiss`, {
      method: 'POST'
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

  async transcribeAudio(
    blob: Blob,
    mimeType?: string | null
  ): Promise<{ text: string }> {
    const form = new FormData()
    const ext = extFromMime(mimeType ?? blob.type ?? null)
    form.append('file', blob, `question.${ext}`)
    return this.requestJson<{ text: string }>(
      '/notes/transcribe',
      {
        method: 'POST',
        body: form
      },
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

  async listSpaces(): Promise<Space[]> {
    return this.requestJson<Space[]>('/spaces')
  }

  async createSpace(name: string, aiRoutingHint = ''): Promise<Space> {
    return this.requestJson<Space>('/spaces', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, ai_routing_hint: aiRoutingHint })
    })
  }

  async updateSpace(
    spaceId: string,
    patch: { name?: string; ai_routing_hint?: string }
  ): Promise<Space> {
    return this.requestJson<Space>(`/spaces/${encodeURIComponent(spaceId)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch)
    })
  }

  async deleteSpace(spaceId: string): Promise<void> {
    await this.requestJson<void>(`/spaces/${encodeURIComponent(spaceId)}`, {
      method: 'DELETE'
    })
  }

  async listSpaceMembers(spaceId: string): Promise<SpaceMember[]> {
    return this.requestJson<SpaceMember[]>(
      `/spaces/${encodeURIComponent(spaceId)}/members`
    )
  }

  async removeSpaceMember(spaceId: string, userId: string): Promise<void> {
    await this.requestJson<void>(
      `/spaces/${encodeURIComponent(spaceId)}/members/${encodeURIComponent(userId)}`,
      { method: 'DELETE' }
    )
  }

  async createSpaceInvite(spaceId: string, invitedEmail?: string): Promise<SpaceInvite> {
    return this.requestJson<SpaceInvite>(
      `/spaces/${encodeURIComponent(spaceId)}/invites`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(invitedEmail ? { invited_email: invitedEmail } : {})
      }
    )
  }

  async getInviteInfo(token: string): Promise<SpaceInvite> {
    return this.requestJson<SpaceInvite>(
      `/spaces/invites/${encodeURIComponent(token)}`
    )
  }

  async acceptInvite(token: string): Promise<Space> {
    return this.requestJson<Space>(
      `/spaces/invites/${encodeURIComponent(token)}/accept`,
      { method: 'POST' }
    )
  }

  async listSpaceNotifications(limit = 30): Promise<SpaceNotification[]> {
    return this.requestJson<SpaceNotification[]>(`/spaces/notifications?limit=${limit}`)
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

  async askFaq(question: string): Promise<{
    answer: string
    sources: Array<{ title: string; section: string; source: string }>
    mode: string
  }> {
    const url = `${this.originBase}/api/public/faq`
    const response = await this.fetchWithTimeout(
      url,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question })
      },
      25_000
    )

    if (!response.ok) {
      let rawDetail = ''
      try {
        const body = (await response.json()) as { detail?: unknown; message?: unknown }
        if (typeof body.detail === 'string' && body.detail) {
          rawDetail = body.detail
        } else if (typeof body.message === 'string' && body.message) {
          rawDetail = body.message
        }
      } catch {
        // ignore non-JSON body
      }
      throw new SyncHttpError(response.status, humanizeHttpStatus(response.status, rawDetail))
    }

    try {
      return (await response.json()) as {
        answer: string
        sources: Array<{ title: string; section: string; source: string }>
        mode: string
      }
    } catch (err) {
      throw new Error(humanizeError(err, 'Сервер вернул некорректный ответ. Попробуйте позже.'))
    }
  }

  async listUserContext(): Promise<
    Array<{
      id: string
      category: string
      title: string
      summary: string
      keywords: string[]
      source_note_id: string | null
      created_at: string
      updated_at: string
    }>
  > {
    return this.requestJson('/profile/context')
  }

  async deleteUserContextItem(itemId: string): Promise<void> {
    await this.requestJson<void>(`/profile/context/${encodeURIComponent(itemId)}`, {
      method: 'DELETE'
    })
  }

  async clearUserContext(): Promise<{ deleted_count: number }> {
    return this.requestJson('/profile/context', {
      method: 'DELETE'
    })
  }

  async searchNotesSemantic(
    query: string,
    spaceId?: string | null,
    limit = 20
  ): Promise<NoteSearchHit[]> {
    const params = new URLSearchParams({
      q: query,
      limit: String(limit)
    })
    if (spaceId) {
      params.set('space_id', spaceId)
    }
    return this.requestJson<NoteSearchHit[]>(`/notes/search?${params.toString()}`)
  }

  async askNotes(question: string, spaceId?: string | null): Promise<NotesAskResponse> {
    return this.requestJson<NotesAskResponse>(
      '/notes/ask',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          question,
          space_id: spaceId && spaceId !== 'all' && spaceId !== 'personal' ? spaceId : null
        })
      },
      35_000
    )
  }

  async getRelatedNotes(noteId: string, limit = 5): Promise<RelatedNoteRef[]> {
    return this.requestJson<RelatedNoteRef[]>(
      `/notes/${encodeURIComponent(noteId)}/related?limit=${limit}`
    )
  }

  async getWeeklyDigest(days = 7, spaceId?: string | null): Promise<WeeklyDigestResponse> {
    const params = new URLSearchParams({ days: String(days) })
    if (spaceId) {
      params.set('space_id', spaceId)
    }
    return this.requestJson<WeeklyDigestResponse>(`/notes/digest?${params.toString()}`, {}, 35_000)
  }

  async getTelegramIntegration(): Promise<TelegramIntegrationStatus> {
    return this.requestJson<TelegramIntegrationStatus>('/profile/integrations/telegram')
  }

  async generateTelegramLinkToken(): Promise<TelegramIntegrationStatus> {
    return this.requestJson<TelegramIntegrationStatus>('/profile/integrations/telegram/link', {
      method: 'POST'
    })
  }

  async unlinkTelegram(): Promise<void> {
    await this.requestJson<void>('/profile/integrations/telegram', {
      method: 'DELETE'
    })
  }

  async downloadExportBlob(path: string): Promise<Blob> {
    const response = await this.fetchWithTimeout(
      `${this.apiBase}${path}`,
      { headers: await this.getAuthHeaders(false) },
      30_000
    )
    if (!response.ok) {
      throw new SyncHttpError(response.status, humanizeHttpStatus(response.status))
    }
    return response.blob()
  }
}
