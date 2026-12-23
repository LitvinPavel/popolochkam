import { useAuthStore } from '@/stores/authStore'

export interface BrainCategory {
  id: string
  name: string
  system_prompt: string
  pinned_doc_ids?: string[]
  rag_scopes?: string[]
  model_override?: string | null
  flags?: Record<string, unknown>
  sort_order: number
  thread_count: number
  created_at: string
  updated_at: string
}

export interface BrainContextPatch {
  system_prompt?: string
  pinned_doc_ids?: string[]
  rag_scopes?: string[]
  model_override?: string | null
  flags?: Record<string, unknown>
}

export interface BrainSpace {
  id: string
  name: string
  description: string
  system_prompt: string
  pinned_doc_ids: string[]
  rag_scopes: string[]
  model_override?: string | null
  flags: Record<string, unknown>
  thread_count: number
  created_at: string
  updated_at: string
}

export interface BrainSpacePayload {
  name: string
  description?: string
  system_prompt?: string
  pinned_doc_ids?: string[]
  rag_scopes?: string[]
  model_override?: string | null
  flags?: Record<string, unknown>
}

export interface ResolvedLink {
  url: string
  title: string
  markdown: string
  source: 'hh_api' | 'httpx_extractor' | 'external_reader' | 'client_manual' | string
  status: 'ok' | 'needs_manual' | 'error'
  error?: string | null
  char_count: number
  fetched_at: string
}

export interface AttachedLinkPayload {
  url: string
  title: string
  markdown: string
  source: string
}

export interface BrainThread {
  id: string
  category_id: string
  space_id?: string | null
  space_name?: string | null
  title: string
  system_prompt?: string
  pinned_doc_ids?: string[]
  rag_scopes?: string[]
  model_override?: string | null
  flags?: Record<string, unknown>
  message_count: number
  created_at: string
  updated_at: string
}

export interface BrainMemorySuggestion {
  slug: string
  title: string
  description: string
  content_append: string
}

export interface BrainNoteRef {
  id: string
  title: string
  tags: string[]
  snippet: string
  kind?: string
}

export interface BrainMessage {
  id: string
  thread_id: string
  role: 'user' | 'assistant'
  content: string
  meta: {
    model?: string
    input_mode?: 'text' | 'audio'
    memory_suggestions?: BrainMemorySuggestion[]
    used_memory_slugs?: string[]
    used_notes?: BrainNoteRef[]
    space_name?: string | null
    attached_links?: Array<{ url: string; title: string; source: string }>
    attachments?: Array<{ filename: string; mime_type: string; size: number }>
  }
  created_at: string
}

export interface BrainChatTurnResponse {
  user_message: BrainMessage
  assistant_message: BrainMessage
  thread_title: string
  used_memory_slugs: string[]
  used_notes: BrainNoteRef[]
  used_model: string
}

export interface BrainMemoryFile {
  id: string
  slug: string
  title: string
  description: string
  content: string
  is_index: boolean
  drive_file_id?: string | null
  drive_mime_type?: string | null
  drive_modified_time?: string | null
  last_synced_at?: string | null
  sync_status: string
  sync_error?: string | null
  backup_count?: number
  created_at: string
  updated_at: string
}

export interface BrainMemoryBackup {
  id: string
  memory_file_id: string
  slug: string
  source: string
  content: string
  content_hash: string
  created_at: string
}

export interface BrainModelUsage {
  model: string
  display_name: string
  category: string
  rpm_used: number
  rpm_limit: number | null
  tpm_used: number
  tpm_limit: number | null
  rpd_used: number
  rpd_limit: number | null
  rpd_remaining: number | null
  tokens_today: number
  errors_429_today: number
  last_used_at: string | null
}

export interface BrainUsageSummary {
  window_date_pt: string
  reset_at: string
  reset_in_sec: number
  models: BrainModelUsage[]
}

export interface DrivePickerFile {
  id: string
  name: string
  mime_type: string
  size: number | null
  modified_time: string | null
  icon_kind: 'image' | 'audio' | 'pdf' | 'gdoc' | 'file' | string
  web_view_link: string | null
}

export interface DrivePickerListResponse {
  configured: boolean
  auth_mode: string
  files: DrivePickerFile[]
}

export interface BrainSyncStatus {
  configured: boolean
  auth_mode: string
  folder_configured: boolean
  last_sync_at: string | null
  last_status: string
  last_error: string | null
  last_summary: {
    pulled?: number
    pushed?: number
    conflicts?: number
    unchanged?: number
    skipped_deletes?: number
  }
  interval_sec: number
}

function getBrainApiBase(): string {
  const configured = (
    import.meta.env.VITE_API_BASE_URL || (import.meta.env.PROD ? '/api' : '')
  )
    .trim()
    .replace(/\/+$/, '')
  if (!configured) {
    throw new Error('API-сервер не настроен')
  }
  if (configured.endsWith('/api/v1')) {
    return `${configured}/brain`
  }
  if (configured === '/api' || configured.endsWith('/api')) {
    return `${configured}/v1/brain`
  }
  return `${configured}/api/v1/brain`
}

async function authHeaders(extra?: Record<string, string>): Promise<Record<string, string>> {
  const authStore = useAuthStore()
  const token = await authStore.getValidAccessToken()
  return {
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...extra
  }
}

async function requestJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = await authHeaders({
    'Content-Type': 'application/json',
    ...((init.headers as Record<string, string>) || {})
  })
  const resp = await fetch(`${getBrainApiBase()}${path}`, {
    ...init,
    headers
  })
  if (!resp.ok) {
    const body = (await resp.json().catch(() => ({}))) as { detail?: string }
    throw new Error(body.detail || `Ошибка сервера (${resp.status})`)
  }
  return (await resp.json()) as T
}

export const brainApi = {
  listCategories(): Promise<BrainCategory[]> {
    return requestJson('/categories')
  },
  createCategory(
    name: string,
    system_prompt = '',
    context: BrainContextPatch = {}
  ): Promise<BrainCategory> {
    return requestJson('/categories', {
      method: 'POST',
      body: JSON.stringify({ name, system_prompt, ...context })
    })
  },
  updateCategory(
    id: string,
    patch: { name?: string } & BrainContextPatch
  ): Promise<BrainCategory> {
    return requestJson(`/categories/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      body: JSON.stringify(patch)
    })
  },
  deleteCategory(id: string): Promise<{ status: string }> {
    return requestJson(`/categories/${encodeURIComponent(id)}`, { method: 'DELETE' })
  },

  listThreads(categoryId?: string): Promise<BrainThread[]> {
    const qs = categoryId ? `?category_id=${encodeURIComponent(categoryId)}` : ''
    return requestJson(`/threads${qs}`)
  },
  listSpaces(): Promise<BrainSpace[]> {
    return requestJson('/spaces')
  },
  createSpace(payload: BrainSpacePayload): Promise<BrainSpace> {
    return requestJson('/spaces', {
      method: 'POST',
      body: JSON.stringify(payload)
    })
  },
  updateSpace(id: string, patch: Partial<BrainSpacePayload>): Promise<BrainSpace> {
    return requestJson(`/spaces/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      body: JSON.stringify(patch)
    })
  },
  deleteSpace(id: string): Promise<{ status: string }> {
    return requestJson(`/spaces/${encodeURIComponent(id)}`, { method: 'DELETE' })
  },

  resolveLink(payload: {
    url: string
    client_content?: string | null
    client_title?: string | null
  }): Promise<ResolvedLink> {
    return requestJson('/links/resolve', {
      method: 'POST',
      body: JSON.stringify(payload)
    })
  },

  createThread(
    category_id: string,
    title = 'Новый чат',
    space_id?: string | null
  ): Promise<BrainThread> {
    return requestJson('/threads', {
      method: 'POST',
      body: JSON.stringify({ category_id, title, space_id: space_id || null })
    })
  },
  updateThread(
    id: string,
    patch: string | ({ title?: string; category_id?: string; space_id?: string | null } & BrainContextPatch)
  ): Promise<BrainThread> {
    const body = typeof patch === 'string' ? { title: patch } : patch
    return requestJson(`/threads/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      body: JSON.stringify(body)
    })
  },
  deleteThread(id: string): Promise<{ status: string }> {
    return requestJson(`/threads/${encodeURIComponent(id)}`, { method: 'DELETE' })
  },

  listMessages(threadId: string): Promise<BrainMessage[]> {
    return requestJson(`/threads/${encodeURIComponent(threadId)}/messages`)
  },
  sendMessage(
    threadId: string,
    content: string,
    use_notes_context = true,
    input_mode: 'text' | 'audio' = 'text',
    attached_links: AttachedLinkPayload[] = []
  ): Promise<BrainChatTurnResponse> {
    return requestJson(`/threads/${encodeURIComponent(threadId)}/messages`, {
      method: 'POST',
      body: JSON.stringify({ content, use_notes_context, input_mode, attached_links })
    })
  },

  async sendMessageWithFiles(
    threadId: string,
    content: string,
    files: Array<{ blob: Blob; filename: string }>,
    use_notes_context = true,
    attached_links: AttachedLinkPayload[] = []
  ): Promise<BrainChatTurnResponse> {
    const headers = await authHeaders()
    const formData = new FormData()
    formData.append('content', content)
    formData.append('use_notes_context', use_notes_context ? 'true' : 'false')
    formData.append('attached_links_json', JSON.stringify(attached_links))
    for (const f of files) {
      formData.append('files', f.blob, f.filename)
    }
    const resp = await fetch(`${getBrainApiBase()}/threads/${encodeURIComponent(threadId)}/messages/multipart`, {
      method: 'POST',
      headers,
      body: formData
    })
    if (!resp.ok) {
      const body = (await resp.json().catch(() => ({}))) as { detail?: string }
      throw new Error(body.detail || `Ошибка сервера (${resp.status})`)
    }
    return (await resp.json()) as BrainChatTurnResponse
  },

  async sendAudioMessage(
    threadId: string,
    blob: Blob,
    filename = 'voice.webm',
    use_notes_context = true
  ): Promise<BrainChatTurnResponse> {
    const headers = await authHeaders()
    const formData = new FormData()
    formData.append('file', blob, filename)
    formData.append('use_notes_context', use_notes_context ? 'true' : 'false')
    const resp = await fetch(`${getBrainApiBase()}/threads/${encodeURIComponent(threadId)}/messages/audio`, {
      method: 'POST',
      headers,
      body: formData
    })
    if (!resp.ok) {
      const body = (await resp.json().catch(() => ({}))) as { detail?: string }
      throw new Error(body.detail || `Ошибка сервера (${resp.status})`)
    }
    return (await resp.json()) as BrainChatTurnResponse
  },

  listMemory(): Promise<BrainMemoryFile[]> {
    return requestJson('/memory')
  },
  upsertMemory(payload: {
    slug: string
    title: string
    description?: string
    content: string
    append?: boolean
  }): Promise<BrainMemoryFile> {
    return requestJson('/memory', {
      method: 'POST',
      body: JSON.stringify(payload)
    })
  },
  updateMemory(
    id: string,
    patch: { slug?: string; title?: string; description?: string; content?: string }
  ): Promise<BrainMemoryFile> {
    return requestJson(`/memory/${encodeURIComponent(id)}`, {
      method: 'PUT',
      body: JSON.stringify(patch)
    })
  },
  deleteMemory(id: string): Promise<{ status: string }> {
    return requestJson(`/memory/${encodeURIComponent(id)}`, { method: 'DELETE' })
  },

  listDriveFiles(query = '', pageSize = 30): Promise<DrivePickerListResponse> {
    const params = new URLSearchParams()
    if (query.trim()) params.set('q', query.trim())
    params.set('page_size', String(pageSize))
    return requestJson(`/drive/files?${params.toString()}`)
  },

  async downloadDriveFile(
    fileId: string,
    fallbackName: string,
    fallbackMime = 'application/octet-stream'
  ): Promise<{ blob: Blob; filename: string; mimeType: string; size: number }> {
    const headers = await authHeaders()
    const resp = await fetch(
      `${getBrainApiBase()}/drive/files/${encodeURIComponent(fileId)}/download`,
      { method: 'GET', headers }
    )
    if (!resp.ok) {
      const body = (await resp.json().catch(() => ({}))) as { detail?: string }
      throw new Error(body.detail || `Не удалось загрузить файл с Google Диска (${resp.status})`)
    }
    const blob = await resp.blob()
    const rawHeader = resp.headers.get('X-Drive-Filename')
    let filename = fallbackName
    if (rawHeader) {
      try {
        filename = decodeURIComponent(rawHeader)
      } catch {
        filename = rawHeader
      }
    }
    const mimeType = (resp.headers.get('Content-Type') || blob.type || fallbackMime)
      .split(';')[0]
      .trim()
      .toLowerCase()
    return {
      blob,
      filename,
      mimeType: mimeType || fallbackMime,
      size: blob.size
    }
  },

  getUsage(): Promise<BrainUsageSummary> {
    return requestJson('/usage')
  },
  getSyncStatus(): Promise<BrainSyncStatus> {
    return requestJson('/memory/sync/status')
  },
  syncMemoryNow(): Promise<BrainSyncStatus> {
    return requestJson('/memory/sync', { method: 'POST' })
  },
  listMemoryBackups(fileId: string): Promise<BrainMemoryBackup[]> {
    return requestJson(`/memory/${encodeURIComponent(fileId)}/backups`)
  },
  restoreMemoryBackup(fileId: string, backupId: string): Promise<BrainMemoryFile> {
    return requestJson(
      `/memory/${encodeURIComponent(fileId)}/backups/${encodeURIComponent(backupId)}/restore`,
      { method: 'POST' }
    )
  },

  async transcribeAudio(blob: Blob, filename = 'voice.webm'): Promise<{ text: string }> {
    const headers = await authHeaders()
    const formData = new FormData()
    formData.append('file', blob, filename)
    const resp = await fetch(`${getBrainApiBase()}/transcribe`, {
      method: 'POST',
      headers,
      body: formData
    })
    if (!resp.ok) {
      const body = (await resp.json().catch(() => ({}))) as { detail?: string }
      throw new Error(body.detail || `Ошибка распознавания (${resp.status})`)
    }
    return (await resp.json()) as { text: string }
  },

  async synthesizeTts(text: string): Promise<{ blob: Blob; model: string }> {
    const headers = await authHeaders({ 'Content-Type': 'application/json' })
    const resp = await fetch(`${getBrainApiBase()}/tts`, {
      method: 'POST',
      headers,
      body: JSON.stringify({ text })
    })
    if (!resp.ok) {
      const body = (await resp.json().catch(() => ({}))) as { detail?: string }
      throw new Error(body.detail || `Ошибка озвучки (${resp.status})`)
    }
    const blob = await resp.blob()
    const model = resp.headers.get('X-TTS-Model') || 'gemini-3.8-flash-lite-tts'
    return { blob, model }
  }
}
