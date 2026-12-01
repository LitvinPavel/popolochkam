import { computed, ref, shallowRef } from 'vue'
import { defineStore } from 'pinia'
import { INITIAL_MOCK_NOTES } from '@/data/mockNotes'
import type { RecordedAudio } from '@/services/audio/RecorderService'
import type { PendingQueueItem, StorageAdapter } from '@/services/storage/StorageAdapter'
import { WebStorageAdapter } from '@/services/storage/WebStorageAdapter'
import { ApiSyncTransport, type NotePatchPayload } from '@/services/sync/ApiSyncTransport'
import { MockSyncTransport } from '@/services/sync/MockSyncTransport'
import { SyncQueueService, type SyncTransport } from '@/services/sync/SyncQueueService'
import { useAuthStore } from '@/stores/authStore'
import type { FlattenedAiQuestion, Note, SyncHealth } from '@/types/note'

const DEMO_SEED_META_KEY = 'demo_seeded_v1'
const POLL_INTERVAL_MS = 2500
const MAX_POLL_ATTEMPTS = 24

function createUuid(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`
}

export const useNotesStore = defineStore('notes', () => {
  const authStore = useAuthStore()
  const storage: StorageAdapter = new WebStorageAdapter()

  const configuredBaseUrl = (
    import.meta.env.VITE_API_BASE_URL || (import.meta.env.PROD ? '/api' : '')
  ).trim()
  const apiTransport: ApiSyncTransport | null = configuredBaseUrl
    ? new ApiSyncTransport({
        baseUrl: configuredBaseUrl,
        token: import.meta.env.VITE_API_TOKEN ?? '',
        getToken: (forceRefresh) => authStore.getValidAccessToken(forceRefresh),
        storage
      })
    : null

  const transport: SyncTransport = apiTransport ?? new MockSyncTransport()

  const notes = ref<Note[]>([])
  const initialized = shallowRef(false)
  const browserOnline = shallowRef(typeof navigator !== 'undefined' ? navigator.onLine : true)
  const simulatedOffline = shallowRef(false)
  const isSyncing = shallowRef(false)
  const lastSyncError = shallowRef<string | null>(null)

  let pollTimer: ReturnType<typeof setInterval> | null = null
  let pollAttempts = 0

  const isOffline = computed(() => !browserOnline.value || simulatedOffline.value)

  const syncQueue = new SyncQueueService(
    storage,
    transport,
    {
      onSyncStateChange(syncing) {
        isSyncing.value = syncing
      },
      onItemUploading(clientId) {
        const target = notes.value.find((n) => n.client_id === clientId)
        if (target) {
          target.status = 'uploading'
        }
      },
      onItemSynced(clientId, serverNote) {
        lastSyncError.value = null
        const existingIdx = notes.value.findIndex((n) => n.id === serverNote.id)
        if (existingIdx !== -1) {
          notes.value = notes.value
            .map((n) => (n.id === serverNote.id ? serverNote : n))
            .filter((n) => n.id === serverNote.id || n.client_id !== clientId)
        } else {
          notes.value = notes.value.filter(
            (n) =>
              n.client_id !== clientId &&
              n.id !== serverNote.id &&
              n.client_id !== serverNote.client_id
          )
          notes.value.unshift(serverNote)
        }
        void storage.saveCachedNotes(notes.value)

        if (
          serverNote.audio_url &&
          !serverNote.audio_url.startsWith('idb://') &&
          !serverNote.audio_url.startsWith('mock://')
        ) {
          void storage.deleteLocalAudio(clientId)
        }

        startPollingIfNeeded()
      },
      onItemFailed(clientId, message, permanent) {
        lastSyncError.value = message
        const target = notes.value.find((n) => n.client_id === clientId)
        if (target) {
          target.status = permanent ? 'failed' : 'pending_sync'
          target.error_message = message
        }
        void storage.saveCachedNotes(notes.value)
      }
    },
    { jitterRatio: 0.2 }
  )

  const sortedNotes = computed(() =>
    [...notes.value].sort(
      (a, b) => new Date(b.recorded_at).getTime() - new Date(a.recorded_at).getTime()
    )
  )

  const pendingCount = computed(
    () =>
      notes.value.filter((n) => n.status === 'pending_sync' || n.status === 'uploading').length
  )

  const syncHealth = computed<SyncHealth>(() => {
    if (isOffline.value) return 'offline'
    if (isSyncing.value) return 'syncing'
    if (lastSyncError.value) return 'error'
    if (pendingCount.value > 0) return 'pending'
    return 'synced'
  })

  const allTags = computed(() => {
    const set = new Set<string>()
    for (const note of notes.value) {
      for (const tag of note.tags) {
        set.add(tag)
      }
    }
    return [...set].sort((a, b) => a.localeCompare(b, 'ru'))
  })

  const openAiQuestions = computed<FlattenedAiQuestion[]>(() =>
    collectAiQuestions(sortedNotes.value, false)
  )

  const allAiQuestions = computed<FlattenedAiQuestion[]>(() =>
    collectAiQuestions(sortedNotes.value, 'all')
  )

  function collectAiQuestions(
    list: Note[],
    filterResolved: boolean | 'all'
  ): FlattenedAiQuestion[] {
    const result: FlattenedAiQuestion[] = []
    for (const note of list) {
      const prompts = note.ai_prompts ?? note.ai_questions ?? []
      for (const q of prompts) {
        if (filterResolved === 'all' || q.resolved === filterResolved) {
          result.push({
            noteId: note.id,
            noteTitle: note.title,
            recordedAt: note.recorded_at,
            tags: note.tags,
            question: q
          })
        }
      }
    }
    return result
  }

  function stopPolling() {
    if (pollTimer !== null) {
      clearInterval(pollTimer)
      pollTimer = null
    }
    pollAttempts = 0
  }

  async function pollActiveNotes(): Promise<void> {
    if (!apiTransport || isOffline.value) {
      stopPolling()
      return
    }
    const active = notes.value.filter(
      (n) => n.status === 'queued' || n.status === 'transcribed'
    )
    if (active.length === 0) {
      stopPolling()
      return
    }

    pollAttempts += 1
    if (pollAttempts > MAX_POLL_ATTEMPTS) {
      stopPolling()
      return
    }

    const results = await Promise.allSettled(active.map((n) => apiTransport.getNote(n.id)))
    let changed = false
    let needsListRefresh = false

    for (let i = 0; i < results.length; i += 1) {
      const res = results[i]
      const queried = active[i]
      if (res.status === 'fulfilled') {
        const updated = res.value
        const idx = notes.value.findIndex(
          (n) => n.id === updated.id || n.client_id === updated.client_id
        )
        if (idx !== -1) {
          notes.value[idx] = updated
          changed = true
        }
      } else if (
        res.reason &&
        typeof res.reason === 'object' &&
        'status' in res.reason &&
        (res.reason as { status: unknown }).status === 404
      ) {
        notes.value = notes.value.filter((n) => n.id !== queried.id)
        changed = true
        needsListRefresh = true
      }
    }

    if (needsListRefresh) {
      try {
        const [serverNotes, queue] = await Promise.all([
          apiTransport.listNotes(),
          storage.getQueue()
        ])
        notes.value = mergeNotesWithQueue(serverNotes, queue)
        changed = true
      } catch {
        // Повторим на следующем тике
      }
    }

    if (changed) {
      void storage.saveCachedNotes(notes.value)
    }

    const stillActive = notes.value.some(
      (n) => n.status === 'queued' || n.status === 'transcribed'
    )
    if (!stillActive) {
      stopPolling()
    }
  }

  function startPollingIfNeeded() {
    if (!apiTransport || isOffline.value) return
    const hasActive = notes.value.some(
      (n) => n.status === 'queued' || n.status === 'transcribed'
    )
    if (!hasActive) {
      stopPolling()
      return
    }
    if (pollTimer !== null) return
    pollAttempts = 0
    pollTimer = setInterval(() => {
      void pollActiveNotes()
    }, POLL_INTERVAL_MS)
  }

  function mergeNotesWithQueue(serverNotes: Note[], queue: PendingQueueItem[]): Note[] {
    const byClientId = new Map<string, Note>()
    for (const srv of serverNotes) {
      byClientId.set(srv.client_id, srv)
    }
    for (const item of queue) {
      if (item.mode === 'append' && item.target_note_id) continue
      if (!byClientId.has(item.client_id)) {
        byClientId.set(item.client_id, buildLocalPendingNote(item))
      }
    }
    return [...byClientId.values()]
  }

  async function init(): Promise<void> {
    if (initialized.value) return
    initialized.value = true

    if (typeof window !== 'undefined') {
      window.addEventListener('online', handleOnline)
      window.addEventListener('offline', handleOffline)
    }
    if (typeof document !== 'undefined') {
      document.addEventListener('visibilitychange', handleVisibilityChange)
    }

    const cached = await storage.getCachedNotes()
    const seeded = await storage.getMeta<boolean>(DEMO_SEED_META_KEY)

    if (!apiTransport && cached.length === 0 && !seeded) {
      notes.value = structuredClone(INITIAL_MOCK_NOTES)
      await storage.saveCachedNotes(notes.value)
      await storage.setMeta(DEMO_SEED_META_KEY, true)
    } else {
      notes.value = cached
    }

    const queue = await storage.getQueue()
    for (const item of queue) {
      if (item.mode === 'append' && item.target_note_id) {
        const target = notes.value.find((n) => n.id === item.target_note_id)
        if (target && target.status === 'uploading') {
          target.status = 'pending_sync'
        }
        continue
      }
      const existing = notes.value.find((n) => n.client_id === item.client_id)
      if (!existing) {
        notes.value.unshift(buildLocalPendingNote(item))
      } else if (existing.status === 'uploading') {
        existing.status = 'pending_sync'
      }
    }

    if (apiTransport && !isOffline.value && authStore.isAuthenticated) {
      try {
        const serverNotes = await apiTransport.listNotes()
        notes.value = mergeNotesWithQueue(serverNotes, queue)
        await storage.saveCachedNotes(notes.value)
      } catch {
        // Сервер может ещё просыпаться — остаёмся на кэше + очереди
      }
    }

    if (!isOffline.value && authStore.isAuthenticated && queue.length > 0) {
      void syncQueue.flush(false)
    }
    if (authStore.isAuthenticated) {
      startPollingIfNeeded()
    }
  }

  function buildLocalPendingNote(item: PendingQueueItem): Note {
    return {
      id: `local-${item.client_id}`,
      client_id: item.client_id,
      source: item.source,
      recorded_at: item.recorded_at,
      duration_sec: item.duration_sec,
      audio_url: item.kind === 'audio' ? `idb://${item.client_id}` : null,
      raw_transcript: item.text,
      title:
        item.kind === 'text'
          ? (item.text ?? 'Текстовая заметка').slice(0, 64)
          : item.hint_tag
            ? `Голосовая заметка #${item.hint_tag}`
            : 'Голосовая заметка',
      summary: 'Сохранено локально и ждёт отправки на сервер.',
      action_items: [],
      ai_prompts: [],
      ai_questions: [],
      tags: item.hint_tag ? [item.hint_tag] : [],
      status: item.permanent_error ? 'failed' : 'pending_sync',
      error_message: item.last_error,
      created_at: item.created_at,
      updated_at: item.created_at
    }
  }

  function handleOnline() {
    browserOnline.value = true
    if (!isOffline.value) {
      void syncQueue.flush(false)
      startPollingIfNeeded()
    }
  }

  function handleOffline() {
    browserOnline.value = false
    syncQueue.clearScheduledRetry()
    stopPolling()
  }

  function handleVisibilityChange() {
    if (typeof document !== 'undefined' && document.visibilityState === 'visible' && !isOffline.value) {
      if (pendingCount.value > 0) {
        void syncQueue.flush(false)
      }
      startPollingIfNeeded()
    }
  }

  async function addVoiceNote(audio: RecordedAudio, tag: string | null): Promise<Note> {
    const clientId = createUuid()
    const nowIso = new Date().toISOString()

    await storage.saveLocalAudio(clientId, audio.blob, audio.mimeType)

    const queueItem: PendingQueueItem = {
      client_id: clientId,
      kind: 'audio',
      recorded_at: nowIso,
      duration_sec: audio.durationSec,
      hint_tag: tag,
      source: 'app',
      mime_type: audio.mimeType,
      text: null,
      blob: audio.blob,
      mode: 'create',
      attempts: 0,
      next_retry_at: 0,
      last_error: null,
      permanent_error: false,
      created_at: nowIso
    }

    const note = buildLocalPendingNote(queueItem)
    notes.value.unshift(note)
    await storage.upsertCachedNote(note)
    await storage.enqueue(queueItem)

    if (!isOffline.value) {
      void syncQueue.flush(true)
    }
    return note
  }

  async function addTextNote(text: string, tag: string | null): Promise<Note> {
    const clientId = createUuid()
    const nowIso = new Date().toISOString()
    const trimmed = text.trim()

    const queueItem: PendingQueueItem = {
      client_id: clientId,
      kind: 'text',
      recorded_at: nowIso,
      duration_sec: null,
      hint_tag: tag,
      source: 'app',
      mime_type: null,
      text: trimmed,
      mode: 'create',
      attempts: 0,
      next_retry_at: 0,
      last_error: null,
      permanent_error: false,
      created_at: nowIso
    }

    const note = buildLocalPendingNote(queueItem)
    notes.value.unshift(note)
    await storage.upsertCachedNote(note)
    await storage.enqueue(queueItem)

    if (!isOffline.value) {
      void syncQueue.flush(true)
    }
    return note
  }

  async function appendVoiceNote(targetNoteId: string, audio: RecordedAudio): Promise<void> {
    const target = notes.value.find((n) => n.id === targetNoteId)
    if (!target) return

    const clientId = createUuid()
    const nowIso = new Date().toISOString()

    await storage.saveLocalAudio(clientId, audio.blob, audio.mimeType)

    const queueItem: PendingQueueItem = {
      client_id: clientId,
      kind: 'audio',
      recorded_at: nowIso,
      duration_sec: audio.durationSec,
      hint_tag: null,
      source: 'app',
      mime_type: audio.mimeType,
      text: null,
      blob: audio.blob,
      target_note_id: targetNoteId,
      mode: 'append',
      attempts: 0,
      next_retry_at: 0,
      last_error: null,
      permanent_error: false,
      created_at: nowIso
    }

    target.status = isOffline.value ? 'pending_sync' : 'uploading'
    target.error_message = null
    target.updated_at = nowIso
    await storage.upsertCachedNote(target)
    await storage.enqueue(queueItem)

    if (!isOffline.value) {
      void syncQueue.flush(true)
    }
  }

  async function appendTextNote(targetNoteId: string, text: string): Promise<void> {
    const target = notes.value.find((n) => n.id === targetNoteId)
    const trimmed = text.trim()
    if (!target || !trimmed) return

    const clientId = createUuid()
    const nowIso = new Date().toISOString()

    const queueItem: PendingQueueItem = {
      client_id: clientId,
      kind: 'text',
      recorded_at: nowIso,
      duration_sec: null,
      hint_tag: null,
      source: 'app',
      mime_type: null,
      text: trimmed,
      target_note_id: targetNoteId,
      mode: 'append',
      attempts: 0,
      next_retry_at: 0,
      last_error: null,
      permanent_error: false,
      created_at: nowIso
    }

    target.raw_transcript = target.raw_transcript
      ? `${target.raw_transcript}\n\n${trimmed}`
      : trimmed
    target.status = isOffline.value ? 'pending_sync' : 'uploading'
    target.error_message = null
    target.updated_at = nowIso
    await storage.upsertCachedNote(target)
    await storage.enqueue(queueItem)

    if (!isOffline.value) {
      void syncQueue.flush(true)
    }
  }

  async function getPlayableAudioUrl(note: Note): Promise<string | null> {
    if (!note.audio_url) return null
    if (note.audio_url.startsWith('idb://')) {
      const clientId = note.audio_url.slice('idb://'.length)
      const record = await storage.getLocalAudio(clientId)
      if (!record) return null
      return URL.createObjectURL(record.blob)
    }
    if (apiTransport && !note.audio_url.startsWith('mock://')) {
      try {
        return await apiTransport.fetchAudioBlobUrl(note.audio_url)
      } catch {
        return null
      }
    }
    return note.audio_url
  }

  function toggleOfflineMode() {
    simulatedOffline.value = !simulatedOffline.value
    if (!isOffline.value) {
      void syncQueue.flush(true)
      startPollingIfNeeded()
    } else {
      syncQueue.clearScheduledRetry()
      stopPolling()
    }
  }

  async function triggerSyncNow(): Promise<void> {
    if (isOffline.value || !authStore.isAuthenticated) return
    await syncQueue.flush(true)
    if (apiTransport) {
      try {
        const [serverNotes, queue] = await Promise.all([
          apiTransport.listNotes(),
          storage.getQueue()
        ])
        notes.value = mergeNotesWithQueue(serverNotes, queue)
        await storage.saveCachedNotes(notes.value)
        if (queue.length === 0) {
          lastSyncError.value = null
        }
      } catch (err) {
        lastSyncError.value =
          err instanceof Error ? err.message : 'Ошибка соединения с сервером'
      }
    }
    startPollingIfNeeded()
  }

  async function onAuthSignedIn(): Promise<void> {
    await triggerSyncNow()
  }

  async function onAuthSignedOut(): Promise<void> {
    stopPolling()
    notes.value = []
    await storage.saveCachedNotes([])
  }

  async function patchNoteOnServer(note: Note, patch: NotePatchPayload): Promise<void> {
    if (!apiTransport || isOffline.value || note.id.startsWith('local-')) return
    try {
      const updated = await apiTransport.updateNote(note.id, patch)
      const idx = notes.value.findIndex((n) => n.id === note.id)
      if (idx !== -1) {
        notes.value[idx] = updated
        void storage.upsertCachedNote(updated)
      }
    } catch {
      // Локальные изменения уже сохранены в IndexedDB
    }
  }

  function toggleActionItem(noteId: string, itemId: string) {
    const note = notes.value.find((n) => n.id === noteId)
    const item = note?.action_items.find((a) => a.id === itemId)
    if (item && note) {
      item.done = !item.done
      note.updated_at = new Date().toISOString()
      void storage.upsertCachedNote(note)
      void patchNoteOnServer(note, { action_items: note.action_items })
    }
  }

  function toggleAiQuestion(noteId: string, questionId: string) {
    const note = notes.value.find((n) => n.id === noteId)
    const prompts = note?.ai_prompts ?? note?.ai_questions
    const q = prompts?.find((item) => item.id === questionId)
    if (q && note) {
      q.resolved = !q.resolved
      note.updated_at = new Date().toISOString()
      void storage.upsertCachedNote(note)
      void patchNoteOnServer(note, { ai_questions: prompts, ai_prompts: prompts })
    }
  }

  async function updateNoteFields(noteId: string, patch: NotePatchPayload): Promise<void> {
    const note = notes.value.find((n) => n.id === noteId)
    if (!note) return
    if (patch.title !== undefined) note.title = patch.title
    if (patch.summary !== undefined) note.summary = patch.summary
    if (patch.tags !== undefined) note.tags = patch.tags
    if (patch.action_items !== undefined) note.action_items = patch.action_items
    if (patch.ai_questions !== undefined) note.ai_questions = patch.ai_questions
    if (patch.ai_prompts !== undefined) note.ai_prompts = patch.ai_prompts
    note.updated_at = new Date().toISOString()
    await storage.upsertCachedNote(note)
    await patchNoteOnServer(note, patch)
  }

  async function reprocessNote(noteId: string, tags?: string[]): Promise<void> {
    const note = notes.value.find((n) => n.id === noteId)
    if (!note || isOffline.value) return

    if (tags !== undefined) {
      note.tags = tags
    }

    if (apiTransport && !note.id.startsWith('local-')) {
      try {
        const updated = await apiTransport.reprocessNote(note.id, tags)
        const idx = notes.value.findIndex((n) => n.id === noteId)
        if (idx !== -1) {
          notes.value[idx] = updated
          await storage.upsertCachedNote(updated)
        }
        startPollingIfNeeded()
        return
      } catch (err) {
        note.error_message = err instanceof Error ? err.message : 'Не удалось отправить на переобработку'
        await storage.upsertCachedNote(note)
        return
      }
    }

    note.error_message = null
    note.status = 'structured'
    note.summary = note.raw_transcript
      ? `Повторно структурировано${note.tags.length ? ` (#${note.tags.join(', #')})` : ''}: ${note.raw_transcript.slice(0, 90)}`
      : note.summary
    note.updated_at = new Date().toISOString()
    await storage.upsertCachedNote(note)
  }

  async function deleteNote(noteId: string): Promise<void> {
    const note = notes.value.find((n) => n.id === noteId)
    notes.value = notes.value.filter((n) => n.id !== noteId)
    await storage.deleteCachedNote(noteId)
    if (note) {
      await storage.removeQueueItem(note.client_id)
      await storage.deleteLocalAudio(note.client_id)
      if (apiTransport && !isOffline.value && !note.id.startsWith('local-')) {
        try {
          await apiTransport.deleteNote(note.id)
        } catch {
          // Игнорируем сетевую ошибку удаления, локально карточка уже удалена
        }
      }
    }
  }

  return {
    notes,
    sortedNotes,
    isOffline,
    simulatedOffline,
    isSyncing,
    lastSyncError,
    pendingCount,
    syncHealth,
    allTags,
    openAiQuestions,
    allAiQuestions,
    init,
    addVoiceNote,
    addTextNote,
    appendVoiceNote,
    appendTextNote,
    getPlayableAudioUrl,
    toggleOfflineMode,
    triggerSyncNow,
    toggleActionItem,
    toggleAiQuestion,
    updateNoteFields,
    reprocessNote,
    deleteNote,
    onAuthSignedIn,
    onAuthSignedOut
  }
})
