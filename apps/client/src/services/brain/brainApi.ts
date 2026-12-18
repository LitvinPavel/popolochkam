import { useAuthStore } from '@/stores/authStore'

export interface BrainCategory {
  id: string
  name: string
  system_prompt: string
  sort_order: number
  thread_count: number
  created_at: string
  updated_at: string
}

export interface BrainThread {
  id: string
  category_id: string
  title: string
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
  createCategory(name: string, system_prompt = ''): Promise<BrainCategory> {
    return requestJson('/categories', {
      method: 'POST',
      body: JSON.stringify({ name, system_prompt })
    })
  },
  updateCategory(id: string, patch: { name?: string; system_prompt?: string }): Promise<BrainCategory> {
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
  createThread(category_id: string, title = 'Новый чат'): Promise<BrainThread> {
    return requestJson('/threads', {
      method: 'POST',
      body: JSON.stringify({ category_id, title })
    })
  },
  updateThread(id: string, title: string): Promise<BrainThread> {
    return requestJson(`/threads/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      body: JSON.stringify({ title })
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
    input_mode: 'text' | 'audio' = 'text'
  ): Promise<BrainChatTurnResponse> {
    return requestJson(`/threads/${encodeURIComponent(threadId)}/messages`, {
      method: 'POST',
      body: JSON.stringify({ content, use_notes_context, input_mode })
    })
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
