import { computed, ref, shallowRef } from 'vue'
import { defineStore } from 'pinia'
import { useToast } from '@/composables/useToast'
import { INITIAL_MOCK_NOTES } from '@/data/mockNotes'
import type { RecordedAudio } from '@/services/audio/RecorderService'
import type {
  PendingMutationItem,
  PendingQueueItem,
  StorageAdapter
} from '@/services/storage/StorageAdapter'
import {
  NativeStorageAdapter,
  isNativeCapacitorPlatform,
  subscribeCapacitorNetwork
} from '@/services/storage/NativeStorageAdapter'
import { WebStorageAdapter } from '@/services/storage/WebStorageAdapter'
import {
  ApiSyncTransport,
  type NotePatchPayload,
  type NotesAskResponse,
  type RelatedNoteRef,
  type WeeklyDigestResponse
} from '@/services/sync/ApiSyncTransport'
import { MockSyncTransport } from '@/services/sync/MockSyncTransport'
import { SyncQueueService, type SyncTransport } from '@/services/sync/SyncQueueService'
import { useAuthStore } from '@/stores/authStore'
import { useSpacesStore } from '@/stores/spacesStore'
import type { Note, NoteActivityItem, NoteKind, SyncHealth } from '@/types/note'
import { humanizeError } from '@/utils/errorMessages'

export type NoteProcessingStep = 'transcribing' | 'structuring' | 'appending'

const DEMO_SEED_META_KEY = 'demo_seeded_v1'
const POLL_INTERVAL_MS = 2500
const MAX_POLL_ATTEMPTS = 90

function createUuid(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`
}

function dedupeNotes(list: Note[]): Note[] {
  const seenIds = new Set<string>()
  const seenClientIds = new Set<string>()
  const result: Note[] = []
  for (const item of list) {
    if (seenIds.has(item.id) || seenClientIds.has(item.client_id)) {
      continue
    }
    seenIds.add(item.id)
    seenClientIds.add(item.client_id)
    result.push(item)
  }
  return result
}

export const useNotesStore = defineStore('notes', () => {
  const authStore = useAuthStore()
  const spacesStore = useSpacesStore()
  const toast = useToast()
  const isNativePlatform = isNativeCapacitorPlatform()
  const storage: StorageAdapter = isNativePlatform
    ? new NativeStorageAdapter()
    : new WebStorageAdapter()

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
  const processingSteps = ref<Record<string, NoteProcessingStep>>({})
  const initialized = shallowRef(false)
  const isInitialLoading = shallowRef(false)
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
        const wasMerged = serverNote.client_id !== clientId
        const remaining = notes.value.filter(
          (n) =>
            n.client_id !== clientId &&
            n.id !== `local-${clientId}` &&
            n.id !== serverNote.id &&
            n.client_id !== serverNote.client_id
        )
        notes.value = dedupeNotes([serverNote, ...remaining])
        void storage.saveCachedNotes(notes.value)

        if (
          serverNote.status === 'structured' &&
          serverNote.audio_url &&
          !serverNote.audio_url.startsWith('idb://') &&
          !serverNote.audio_url.startsWith('mock://')
        ) {
          void storage.deleteLocalAudio(clientId)
        }

        if (serverNote.status === 'transcribed' && apiTransport && !isOffline.value) {
          toast.info('Расшифровка готова, обрабатываю…', 2200)
          void structureNote(serverNote.id)
        } else if (serverNote.status === 'structured') {
          toast.success(wasMerged ? 'Существующая заметка дополнена' : 'Заметка обработана')
        }

        startPollingIfNeeded()
      },
      onItemFailed(clientId, message, permanent) {
        lastSyncError.value = message
        toast.error(message)
        const target = notes.value.find((n) => n.client_id === clientId)
        if (target) {
          target.status = permanent ? 'failed' : 'pending_sync'
          target.error_message = message
        }
        void storage.saveCachedNotes(notes.value)
      },
      onMutationSynced(_mutation, serverNote) {
        lastSyncError.value = null
        const idx = notes.value.findIndex((n) => n.id === serverNote.id)
        if (idx !== -1) {
          notes.value[idx] = serverNote
          void storage.upsertCachedNote(serverNote)
        }
      }
    },
    { jitterRatio: 0.2 }
  )

  const sortedNotes = computed(() =>
    [...notes.value].sort(
      (a, b) => new Date(b.recorded_at).getTime() - new Date(a.recorded_at).getTime()
    )
  )

  const pendingNotes = computed(() =>
    sortedNotes.value.filter((n) => n.status !== 'structured')
  )

  const pendingCount = computed(
    () =>
      notes.value.filter(
        (n) =>
          n.status === 'pending_sync' ||
          n.status === 'uploading' ||
          n.status === 'queued' ||
          n.status === 'transcribed'
      ).length
  )

  const hasActiveProcessing = computed(() => Object.keys(processingSteps.value).length > 0)

  const syncHealth = computed<SyncHealth>(() => {
    if (isOffline.value) return 'offline'
    if (isSyncing.value || hasActiveProcessing.value) return 'syncing'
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
          const prevStatus = notes.value[idx].status
          notes.value[idx] = updated
          changed = true
          if (
            (prevStatus === 'queued' || prevStatus === 'transcribed') &&
            updated.status === 'structured'
          ) {
            toast.success(`Заметка готова: ${updated.title || 'без названия'}`)
          } else if (
            (prevStatus === 'queued' || prevStatus === 'transcribed') &&
            updated.status === 'failed'
          ) {
            toast.error(updated.error_message || 'Не удалось обработать заметку')
          }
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
        const [serverNotes, queue, mutations] = await Promise.all([
          apiTransport.listNotes(),
          storage.getQueue(),
          storage.getMutations ? storage.getMutations() : Promise.resolve([])
        ])
        notes.value = mergeNotesWithQueue(serverNotes, queue, mutations)
        changed = true
      } catch {
        // Повторим на следующем тике
      }
    }

    if (changed) {
      notes.value = dedupeNotes(notes.value)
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

  function applyPendingMutations(noteList: Note[], mutations: PendingMutationItem[]): Note[] {
    if (mutations.length === 0) return noteList
    const byNoteId = new Map<string, Note>()
    for (const n of noteList) {
      byNoteId.set(n.id, n)
    }
    for (const mut of mutations) {
      const target = byNoteId.get(mut.note_id)
      if (!target) continue
      if (mut.kind === 'toggle_action') {
        const item = target.action_items.find((a) => a.id === mut.action_id)
        if (item) {
          item.done = Boolean(mut.done)
          item.updated_at = mut.created_at
          target.updated_at = mut.created_at
        }
      } else if (mut.kind === 'add_action' && mut.text) {
        const exists = target.action_items.some((a) => a.id === mut.action_id)
        if (!exists) {
          target.action_items.push({
            id: mut.action_id,
            text: mut.text,
            done: false,
            created_by: authStore.userId,
            updated_at: mut.created_at
          })
          target.updated_at = mut.created_at
        }
      }
    }
    return noteList
  }

  function mergeNotesWithQueue(
    serverNotes: Note[],
    queue: PendingQueueItem[],
    mutations: PendingMutationItem[] = []
  ): Note[] {
    const byClientId = new Map<string, Note>()
    for (const srv of serverNotes) {
      byClientId.set(srv.client_id, srv)
    }
    for (const item of queue) {
      if (!byClientId.has(item.client_id)) {
        byClientId.set(item.client_id, buildLocalPendingNote(item))
      }
    }
    return applyPendingMutations(dedupeNotes([...byClientId.values()]), mutations)
  }

  async function init(): Promise<void> {
    if (initialized.value) return
    initialized.value = true

    if (isNativePlatform) {
      void subscribeCapacitorNetwork((connected) => {
        if (connected) {
          if (!browserOnline.value) handleOnline()
        } else if (browserOnline.value) {
          handleOffline()
        }
      })
    } else if (typeof window !== 'undefined') {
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
      notes.value = dedupeNotes(cached)
    }

    const [queue, mutations] = await Promise.all([
      storage.getQueue(),
      storage.getMutations ? storage.getMutations() : Promise.resolve([])
    ])
    for (const item of queue) {
      const existing = notes.value.find((n) => n.client_id === item.client_id)
      if (!existing) {
        notes.value.unshift(buildLocalPendingNote(item))
      } else if (existing.status === 'uploading') {
        existing.status = 'pending_sync'
      }
    }
    notes.value = applyPendingMutations(dedupeNotes(notes.value), mutations)

    if (apiTransport && !isOffline.value && authStore.isAuthenticated) {
      isInitialLoading.value = true
      try {
        const serverNotes = await apiTransport.listNotes()
        notes.value = mergeNotesWithQueue(serverNotes, queue, mutations)
        await storage.saveCachedNotes(notes.value)
      } catch {
        // Сервер может ещё просыпаться — остаёмся на кэше + очереди
      } finally {
        isInitialLoading.value = false
      }
    }

    if (!isOffline.value && authStore.isAuthenticated && (queue.length > 0 || mutations.length > 0)) {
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
      tags: item.hint_tag ? [item.hint_tag] : [],
      kind: item.kind_hint ?? 'idea',
      status: item.permanent_error ? 'failed' : 'pending_sync',
      due_at: null,
      space_id: item.space_id ?? null,
      space_name: item.space_id
        ? (spacesStore.spaces.find((s) => s.id === item.space_id)?.name ?? null)
        : null,
      created_by: item.created_by ?? null,
      error_message: item.last_error,
      created_at: item.created_at,
      updated_at: item.created_at
    }
  }

  function handleOnline() {
    browserOnline.value = true
    toast.info('Соединение восстановлено', 2200)
    if (!isOffline.value) {
      void syncQueue.flush(false)
      startPollingIfNeeded()
    }
  }

  function handleOffline() {
    browserOnline.value = false
    toast.info('Нет сети — работаем локально', 2500)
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

  async function addVoiceNote(
    audio: RecordedAudio,
    tag: string | null,
    spaceId: string | null = null,
    kindHint: NoteKind | null = null
  ): Promise<Note> {
    const clientId = createUuid()
    const nowIso = new Date().toISOString()

    await storage.saveLocalAudio(clientId, audio.blob, audio.mimeType)

    const queueItem: PendingQueueItem = {
      client_id: clientId,
      kind: 'audio',
      kind_hint: kindHint,
      recorded_at: nowIso,
      duration_sec: audio.durationSec,
      hint_tag: tag,
      source: 'app',
      mime_type: audio.mimeType,
      text: null,
      space_id: spaceId,
      created_by: authStore.userId,
      blob: audio.blob,
      attempts: 0,
      next_retry_at: 0,
      last_error: null,
      permanent_error: false,
      created_at: nowIso
    }

    const note = buildLocalPendingNote(queueItem)
    notes.value = dedupeNotes([note, ...notes.value])
    await storage.upsertCachedNote(note)
    await storage.enqueue(queueItem)

    if (!isOffline.value) {
      toast.info('Запись отправлена на расшифровку…', 2500)
      void syncQueue.flush(true)
    } else {
      toast.info('Запись сохранена офлайн')
    }
    return note
  }

  async function addTextNote(
    text: string,
    tag: string | null,
    spaceId: string | null = null,
    kindHint: NoteKind | null = null
  ): Promise<Note> {
    const clientId = createUuid()
    const nowIso = new Date().toISOString()
    const trimmed = text.trim()

    const queueItem: PendingQueueItem = {
      client_id: clientId,
      kind: 'text',
      kind_hint: kindHint,
      recorded_at: nowIso,
      duration_sec: null,
      hint_tag: tag,
      source: 'app',
      mime_type: null,
      text: trimmed,
      space_id: spaceId,
      created_by: authStore.userId,
      attempts: 0,
      next_retry_at: 0,
      last_error: null,
      permanent_error: false,
      created_at: nowIso
    }

    const note = buildLocalPendingNote(queueItem)
    notes.value = dedupeNotes([note, ...notes.value])
    await storage.upsertCachedNote(note)
    await storage.enqueue(queueItem)

    if (!isOffline.value) {
      toast.info('Заметка отправляется на обработку…', 2200)
      void syncQueue.flush(true)
    } else {
      toast.info('Текст сохранён офлайн')
    }
    return note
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
        const [serverNotes, queue, mutations] = await Promise.all([
          apiTransport.listNotes(),
          storage.getQueue(),
          storage.getMutations ? storage.getMutations() : Promise.resolve([])
        ])
        notes.value = mergeNotesWithQueue(serverNotes, queue, mutations)
        await storage.saveCachedNotes(notes.value)
        if (queue.length === 0) {
          lastSyncError.value = null
        }
      } catch (err) {
        lastSyncError.value = humanizeError(err, 'Ошибка соединения с сервером')
      }
    }
    startPollingIfNeeded()
  }

  async function onAuthSignedIn(): Promise<void> {
    await triggerSyncNow()
  }

  async function onAuthSignedOut(): Promise<void> {
    stopPolling()
    processingSteps.value = {}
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
      toast.success('Изменения сохранены', 2200)
    } catch (err) {
      toast.error(humanizeError(err, 'Не удалось сохранить изменения на сервере'))
    }
  }

  function toggleActionItem(noteId: string, itemId: string) {
    const note = notes.value.find((n) => n.id === noteId)
    const item = note?.action_items.find((a) => a.id === itemId)
    if (!item || !note) return

    const nextDone = !item.done
    const nowIso = new Date().toISOString()
    const actorLabel = authStore.userEmail ? authStore.userEmail.split('@')[0] : null
    item.done = nextDone
    item.completed_by = nextDone ? authStore.userId : null
    item.completed_by_label = nextDone ? actorLabel : null
    item.updated_at = nowIso
    note.updated_at = nowIso
    void storage.upsertCachedNote(note)
    toast.info(nextDone ? 'Задача выполнена' : 'Задача возвращена в работу', 1800)

    if (apiTransport && !note.id.startsWith('local-')) {
      const mutation: PendingMutationItem = {
        id: createUuid(),
        note_id: note.id,
        kind: 'toggle_action',
        action_id: itemId,
        done: nextDone,
        attempts: 0,
        next_retry_at: 0,
        last_error: null,
        permanent_error: false,
        created_at: nowIso
      }
      void storage.enqueueMutation?.(mutation).then(() => {
        if (!isOffline.value) {
          void syncQueue.flush(true)
        }
      })
    }
  }

  function addActionItem(noteId: string, text: string) {
    const note = notes.value.find((n) => n.id === noteId)
    const cleanText = text.trim()
    if (!note || !cleanText) return

    const actionId = `a-${createUuid().slice(0, 8)}`
    const nowIso = new Date().toISOString()
    const actorLabel = authStore.userEmail ? authStore.userEmail.split('@')[0] : null

    note.action_items.push({
      id: actionId,
      text: cleanText,
      done: false,
      created_by: authStore.userId,
      created_by_label: actorLabel,
      completed_by: null,
      completed_by_label: null,
      updated_at: nowIso
    })
    note.updated_at = nowIso
    void storage.upsertCachedNote(note)
    toast.success('Задача добавлена', 2000)

    if (apiTransport && !note.id.startsWith('local-')) {
      const mutation: PendingMutationItem = {
        id: createUuid(),
        note_id: note.id,
        kind: 'add_action',
        action_id: actionId,
        text: cleanText,
        attempts: 0,
        next_retry_at: 0,
        last_error: null,
        permanent_error: false,
        created_at: nowIso
      }
      void storage.enqueueMutation?.(mutation).then(() => {
        if (!isOffline.value) {
          void syncQueue.flush(true)
        }
      })
    }
  }

  async function appendToNote(
    noteId: string,
    payload: { text?: string; audio?: RecordedAudio }
  ): Promise<Note | null> {
    if (!apiTransport || isOffline.value || noteId.startsWith('local-')) {
      toast.error('Дополнение доступно при подключении к серверу')
      return null
    }
    if (processingSteps.value[noteId]) return null

    processingSteps.value[noteId] = 'appending'
    try {
      const updated = payload.audio
        ? await apiTransport.appendNoteAudio(
            noteId,
            payload.audio.blob,
            payload.audio.mimeType
          )
        : await apiTransport.appendNoteText(noteId, (payload.text ?? '').trim())

      const idx = notes.value.findIndex((n) => n.id === noteId)
      if (idx !== -1) {
        notes.value[idx] = updated
      } else {
        notes.value = dedupeNotes([updated, ...notes.value])
      }
      await storage.upsertCachedNote(updated)
      toast.success('Заметка дополнена')
      return updated
    } catch (err) {
      const msg = humanizeError(err, 'Не удалось дополнить заметку')
      toast.error(msg)
      throw err
    } finally {
      delete processingSteps.value[noteId]
    }
  }

  async function refreshSingleNote(noteId: string): Promise<Note | null> {
    if (!apiTransport || isOffline.value || noteId.startsWith('local-')) return null
    try {
      const fresh = await apiTransport.getNote(noteId)
      const idx = notes.value.findIndex((n) => n.id === noteId)
      if (idx !== -1) {
        notes.value[idx] = fresh
        await storage.upsertCachedNote(fresh)
      }
      return fresh
    } catch {
      return null
    }
  }

  async function fetchNoteActivity(noteId: string): Promise<NoteActivityItem[]> {
    if (!apiTransport || isOffline.value || noteId.startsWith('local-')) return []
    try {
      return await apiTransport.getNoteActivity(noteId)
    } catch {
      return []
    }
  }

  async function updateNoteFields(noteId: string, patch: NotePatchPayload): Promise<void> {
    const note = notes.value.find((n) => n.id === noteId)
    if (!note) return
    if (patch.title !== undefined) note.title = patch.title
    if (patch.summary !== undefined) note.summary = patch.summary
    if (patch.kind !== undefined) note.kind = patch.kind
    if (patch.tags !== undefined) note.tags = patch.tags
    if (patch.action_items !== undefined) note.action_items = patch.action_items
    if (patch.due_at !== undefined) note.due_at = patch.due_at
    if (patch.space_id !== undefined) {
      note.space_id = patch.space_id
      note.space_name = patch.space_id
        ? (spacesStore.spaces.find((s) => s.id === patch.space_id)?.name ?? note.space_name ?? null)
        : null
    }
    note.updated_at = new Date().toISOString()
    await storage.upsertCachedNote(note)
    await patchNoteOnServer(note, patch)
  }

  async function transcribeNote(noteId: string): Promise<void> {
    const note = notes.value.find((n) => n.id === noteId)
    if (!note || isOffline.value || processingSteps.value[noteId]) return

    if (note.id.startsWith('local-')) {
      await triggerSyncNow()
      return
    }

    if (!apiTransport) {
      note.error_message = null
      note.status = 'transcribed'
      await storage.upsertCachedNote(note)
      return
    }

    const prevStatus = note.status
    processingSteps.value[noteId] = 'transcribing'
    note.status = 'queued'
    note.error_message = null
    try {
      const localRecord = await storage.getLocalAudio(note.client_id)
      const updated = await apiTransport.transcribeNote(
        note.id,
        localRecord?.blob ?? null,
        localRecord?.mime_type ?? null
      )
      const remaining = notes.value.filter(
        (n) => n.id !== note.id && n.id !== updated.id && n.client_id !== updated.client_id
      )
      notes.value = dedupeNotes([updated, ...remaining])
      await storage.saveCachedNotes(notes.value)

      if (updated.status === 'queued') {
        toast.info('Поставлено в очередь — обработаю в фоне…', 2500)
        startPollingIfNeeded()
      } else if (updated.status === 'transcribed' && updated.raw_transcript) {
        toast.info('Аудио расшифровано, пересобираю заметку…', 2000)
        delete processingSteps.value[noteId]
        await structureNote(updated.id)
      } else {
        toast.success('Аудио расшифровано')
      }
    } catch (err) {
      const statusCode =
        err && typeof err === 'object' && 'status' in err && typeof err.status === 'number'
          ? err.status
          : null
      if (statusCode === 410) {
        note.audio_expired = true
        note.audio_url = null
        note.status = note.raw_transcript ? prevStatus : 'failed'
        const msg = humanizeError(
          err,
          'Аудиозапись уже удалена с сервера — повторная расшифровка недоступна'
        )
        note.error_message = note.raw_transcript ? null : msg
        await storage.upsertCachedNote(note)
        toast.error(msg)
      } else {
        const msg = humanizeError(err, 'Не удалось расшифровать аудио')
        note.status = 'failed'
        note.error_message = msg
        await storage.upsertCachedNote(note)
        toast.error(msg)
      }
    } finally {
      delete processingSteps.value[noteId]
    }
  }

  async function structureNote(noteId: string, tags?: string[]): Promise<void> {
    const note = notes.value.find((n) => n.id === noteId)
    if (!note || isOffline.value || processingSteps.value[noteId]) return

    if (tags !== undefined) {
      note.tags = tags
    }

    if (note.id.startsWith('local-')) {
      await triggerSyncNow()
      return
    }

    if (!apiTransport) {
      note.error_message = null
      note.status = 'structured'
      note.summary = note.raw_transcript
        ? `Повторно структурировано${note.tags.length ? ` (#${note.tags.join(', #')})` : ''}: ${note.raw_transcript.slice(0, 90)}`
        : note.summary
      note.updated_at = new Date().toISOString()
      await storage.upsertCachedNote(note)
      return
    }

    processingSteps.value[noteId] = 'structuring'
    note.error_message = null
    try {
      const updated = await apiTransport.structureNote(note.id, tags)
      const remaining = notes.value.filter(
        (n) => n.id !== note.id && n.id !== updated.id && n.client_id !== updated.client_id
      )
      notes.value = dedupeNotes([updated, ...remaining])
      await storage.saveCachedNotes(notes.value)
      if (
        updated.status === 'structured' &&
        updated.audio_url &&
        !updated.audio_url.startsWith('idb://') &&
        !updated.audio_url.startsWith('mock://')
      ) {
        void storage.deleteLocalAudio(note.client_id)
      }
      if (updated.status === 'queued') {
        toast.info('Поставлено в очередь — пересоберу в фоне…', 2500)
        startPollingIfNeeded()
      } else {
        toast.success('Заметка структурирована')
        startPollingIfNeeded()
      }
    } catch (err) {
      const msg = humanizeError(err, 'Не удалось обработать заметку')
      note.status = 'failed'
      note.error_message = msg
      await storage.upsertCachedNote(note)
      toast.error(msg)
    } finally {
      delete processingSteps.value[noteId]
    }
  }

  async function reprocessNote(noteId: string, tags?: string[]): Promise<void> {
    const note = notes.value.find((n) => n.id === noteId)
    if (!note || isOffline.value) return

    if (note.id.startsWith('local-')) {
      await triggerSyncNow()
      return
    }

    if (note.raw_transcript) {
      await structureNote(noteId, tags)
      return
    }

    await transcribeNote(noteId)
  }

  async function confirmNoteMerge(noteId: string, targetNoteId?: string): Promise<Note | null> {
    const note = notes.value.find((n) => n.id === noteId)
    if (!note) return null

    if (apiTransport && !isOffline.value && !note.id.startsWith('local-')) {
      try {
        const merged = await apiTransport.confirmNoteMerge(note.id, targetNoteId)
        const remaining = notes.value.filter(
          (n) => n.id !== note.id && n.id !== merged.id && n.client_id !== merged.client_id
        )
        notes.value = dedupeNotes([merged, ...remaining])
        await storage.deleteCachedNote(note.id)
        await storage.upsertCachedNote(merged)
        await storage.deleteLocalAudio(note.client_id)
        toast.success('Заметки объединены')
        return merged
      } catch (err) {
        toast.error(humanizeError(err, 'Не удалось объединить заметки'))
        return null
      }
    }

    const targetId = targetNoteId ?? note.merge_candidate_note_id
    const target = targetId ? notes.value.find((n) => n.id === targetId) : undefined
    if (!target) {
      toast.error('Исходная заметка не найдена')
      return null
    }

    if (note.summary && !target.summary.includes(note.summary)) {
      target.summary = target.summary ? `${target.summary}\n${note.summary}` : note.summary
    }
    if (note.raw_transcript) {
      target.raw_transcript = target.raw_transcript
        ? `${target.raw_transcript}\n\n${note.raw_transcript}`
        : note.raw_transcript
    }
    const existingTexts = new Set(target.action_items.map((a) => a.text.trim().toLowerCase()))
    for (const item of note.action_items) {
      if (!existingTexts.has(item.text.trim().toLowerCase())) {
        target.action_items.push({ ...item })
        existingTexts.add(item.text.trim().toLowerCase())
      }
    }
    target.tags = [...new Set([...target.tags, ...note.tags])].slice(0, 8)
    target.updated_at = new Date().toISOString()
    notes.value = notes.value.filter((n) => n.id !== note.id)
    await storage.deleteCachedNote(note.id)
    await storage.upsertCachedNote(target)
    toast.success('Заметки объединены')
    return target
  }

  async function dismissNoteMerge(noteId: string): Promise<void> {
    const note = notes.value.find((n) => n.id === noteId)
    if (!note) return

    if (apiTransport && !isOffline.value && !note.id.startsWith('local-')) {
      try {
        const updated = await apiTransport.dismissNoteMerge(note.id)
        const idx = notes.value.findIndex((n) => n.id === note.id)
        if (idx !== -1) {
          notes.value[idx] = updated
        }
        await storage.upsertCachedNote(updated)
        toast.info('Заметка сохранена отдельно', 2000)
        return
      } catch (err) {
        toast.error(humanizeError(err, 'Не удалось отклонить слияние'))
        return
      }
    }

    note.merge_candidate_note_id = null
    note.merge_candidate = null
    note.updated_at = new Date().toISOString()
    await storage.upsertCachedNote(note)
    toast.info('Заметка сохранена отдельно', 2000)
  }

  async function deleteNote(noteId: string): Promise<void> {
    const note = notes.value.find((n) => n.id === noteId)
    delete processingSteps.value[noteId]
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
    toast.info('Заметка удалена', 2200)
  }

  async function searchNotesSemantic(
    query: string,
    spaceId?: string | null
  ): Promise<Note[] | null> {
    const trimmed = query.trim()
    if (!trimmed || !apiTransport || isOffline.value || !authStore.isAuthenticated) {
      return null
    }
    try {
      const hits = await apiTransport.searchNotesSemantic(trimmed, spaceId, 25)
      return hits.map((h) => h.note)
    } catch {
      return null
    }
  }

  async function transcribeSpeech(audio: RecordedAudio): Promise<string> {
    if (!apiTransport || isOffline.value || !authStore.isAuthenticated) {
      throw new Error('Голосовой ввод доступен при подключении к серверу.')
    }
    const result = await apiTransport.transcribeAudio(audio.blob, audio.mimeType)
    return (result.text ?? '').trim()
  }

  async function askKnowledgeBase(
    question: string,
    spaceId?: string | null
  ): Promise<NotesAskResponse> {
    const trimmed = question.trim()
    if (!trimmed || trimmed.length < 2) {
      throw new Error('Введите вопрос (минимум 2 символа)')
    }

    if (apiTransport && !isOffline.value && authStore.isAuthenticated) {
      return apiTransport.askNotes(trimmed, spaceId)
    }

    const qLower = trimmed.toLowerCase()
    const tokens = qLower
      .split(/[^\p{L}\p{N}]+/u)
      .filter((t) => t.length >= 2)

    const wantsOpenTasks =
      /(открыт|незаверш|текущ|активн|надо|нужно|сделат|дел|задач|список|план|осталось)/u.test(qLower)
    const wantsDoneTasks =
      /(выполн|заверш|готово|сделал|закрыт)/u.test(qLower)
    const wantsIdeas =
      /(иде|мысл|задумк|вдохновен|проект)/u.test(qLower)
    const wantsSchedule =
      /(сегодня|завтра|недел|срок|дедлайн|напомин|когда)/u.test(qLower)

    const scoped = sortedNotes.value.filter((note) => {
      if (spaceId === 'personal') return !note.space_id
      if (spaceId && spaceId !== 'all') return note.space_id === spaceId
      return true
    })

    const scored = scoped
      .map((note) => {
        const hay = [
          note.title,
          note.summary,
          note.raw_transcript ?? '',
          ...note.tags,
          ...note.action_items.map((a) => a.text)
        ]
          .join(' ')
          .toLowerCase()
        let score = tokens.reduce((acc, tok) => (hay.includes(tok) ? acc + 1 : acc), 0)
        const openCount = note.action_items.filter((a) => !a.done).length
        const doneCount = note.action_items.filter((a) => a.done).length
        if (wantsOpenTasks && (openCount > 0 || note.kind === 'task')) {
          score += 2 + Math.min(openCount, 3) * 0.5
        }
        if (wantsDoneTasks && doneCount > 0) {
          score += 2
        }
        if (wantsIdeas && note.kind === 'idea') {
          score += 2
        }
        if (wantsSchedule && note.due_at) {
          score += 1.5
        }
        return { note, score }
      })
      .filter((item) => item.score > 0)
      .sort((a, b) => b.score - a.score)
      .slice(0, 6)

    if (scored.length === 0) {
      return {
        answer: 'В локальных заметках пока не нашлось релевантных записей по этому вопросу.',
        sources: [],
        mode: 'no_match'
      }
    }

    const sources = scored.map(({ note, score }) => ({
      id: note.id,
      title: note.title || 'Заметка',
      recorded_at: note.recorded_at,
      snippet: (note.summary || note.raw_transcript || note.title).slice(0, 180),
      score
    }))
    const bullets = sources
      .slice(0, 4)
      .map((s, idx) => `- [${idx + 1}] ${s.title}: ${s.snippet}`)
      .join('\n')
    return {
      answer: `Офлайн-поиск по вашим заметкам:\n${bullets}`,
      sources,
      mode: 'offline_fallback'
    }
  }

  async function fetchRelatedNotes(noteId: string): Promise<RelatedNoteRef[]> {
    const target = notes.value.find((n) => n.id === noteId)
    if (!target) return []

    if (apiTransport && !isOffline.value && authStore.isAuthenticated && !noteId.startsWith('local-')) {
      try {
        return await apiTransport.getRelatedNotes(noteId, 5)
      } catch {
        // Откатываемся на локальный расчёт связей
      }
    }

    const genericTags = new Set([
      'дела',
      'дело',
      'задача',
      'задачи',
      'идея',
      'идеи',
      'мысль',
      'мысли',
      'заметка',
      'заметки',
      'напоминание',
      'список'
    ])
    const targetTags = new Set(
      target.tags
        .map((t) => t.trim().toLowerCase())
        .filter((t) => Boolean(t) && !genericTags.has(t))
    )
    const targetTokens = new Set(
      [target.title, target.summary, ...target.tags]
        .join(' ')
        .toLowerCase()
        .split(/[^\p{L}\p{N}]+/u)
        .filter((w) => w.length >= 4)
    )

    const candidates = notes.value
      .filter((n) => n.id !== target.id && (!target.space_id || n.space_id === target.space_id))
      .map((n) => {
        const sharedTags = n.tags.filter((t) => targetTags.has(t.trim().toLowerCase()))
        const words = [n.title, n.summary, ...n.tags]
          .join(' ')
          .toLowerCase()
          .split(/[^\p{L}\p{N}]+/u)
          .filter((w) => w.length >= 4)
        const overlap = words.filter((w) => targetTokens.has(w)).length
        const score = sharedTags.length * 1.4 + overlap * 0.4
        return { note: n, sharedTags, score }
      })
      .filter((x) => x.score >= 0.8 || x.sharedTags.length > 0)
      .sort((a, b) => b.score - a.score)
      .slice(0, 5)
      .sort((a, b) => new Date(a.note.recorded_at).getTime() - new Date(b.note.recorded_at).getTime())

    return candidates.map(({ note, sharedTags, score }) => ({
      id: note.id,
      title: note.title,
      recorded_at: note.recorded_at,
      snippet: (note.summary || note.raw_transcript || note.title).slice(0, 180),
      shared_tags: sharedTags,
      open_tasks_count: note.action_items.filter((a) => !a.done).length,
      total_tasks_count: note.action_items.length,
      score: Number(score.toFixed(2))
    }))
  }

  async function fetchWeeklyDigest(
    days = 7,
    spaceId?: string | null
  ): Promise<WeeklyDigestResponse> {
    if (apiTransport && !isOffline.value && authStore.isAuthenticated) {
      try {
        return await apiTransport.getWeeklyDigest(days, spaceId)
      } catch {
        // Откатываемся на локальный расчёт дайджеста
      }
    }

    const now = new Date()
    const cutoff = new Date(now.getTime() - days * 24 * 60 * 60 * 1000)
    const periodNotes = sortedNotes.value.filter((note) => {
      if (spaceId === 'personal' && note.space_id) return false
      if (spaceId && spaceId !== 'all' && spaceId !== 'personal' && note.space_id !== spaceId) {
        return false
      }
      return new Date(note.recorded_at).getTime() >= cutoff.getTime()
    })

    const tagCounts = new Map<string, number>()
    const openTasks: WeeklyDigestResponse['open_tasks'] = []
    let completedTasksCount = 0
    let ideasCount = 0

    for (const note of periodNotes) {
      for (const tag of note.tags) {
        tagCounts.set(tag, (tagCounts.get(tag) ?? 0) + 1)
      }
      const lowerTags = note.tags.map((t) => t.toLowerCase())
      if (
        lowerTags.some((t) => t === 'идея' || t === 'проект' || t === 'мысль') ||
        note.action_items.length === 0
      ) {
        ideasCount += 1
      }
      for (const item of note.action_items) {
        if (item.done) {
          completedTasksCount += 1
        } else {
          openTasks.push({
            note_id: note.id,
            note_title: note.title,
            text: item.text,
            recorded_at: note.recorded_at
          })
        }
      }
    }

    const topTopics = [...tagCounts.entries()]
      .sort((a, b) => b[1] - a[1])
      .slice(0, 5)
      .map(([tag, count]) => ({ tag, count }))

    const highlightNotes = periodNotes.slice(0, 6).map((note) => ({
      id: note.id,
      title: note.title,
      recorded_at: note.recorded_at,
      snippet: (note.summary || note.raw_transcript || note.title).slice(0, 180),
      tags: note.tags.slice(0, 4)
    }))

    const topicsText = topTopics.slice(0, 3).map((t) => `#${t.tag}`).join(', ')
    const aiSummary =
      periodNotes.length === 0
        ? `За последние ${days} дн. новых заметок пока не было.`
        : [
            `За последние ${days} дн. добавлено заметок: ${periodNotes.length} (идей: ${ideasCount}).`,
            topicsText ? `Частые темы: ${topicsText}.` : '',
            openTasks.length > 0
              ? `Незавершённых задач: ${openTasks.length}.`
              : 'Все задачи периода выполнены.'
          ]
            .filter(Boolean)
            .join(' ')

    return {
      period_days: days,
      period_start: cutoff.toISOString(),
      period_end: now.toISOString(),
      total_notes: periodNotes.length,
      ideas_count: ideasCount,
      open_tasks_count: openTasks.length,
      completed_tasks_count: completedTasksCount,
      top_topics: topTopics,
      open_tasks: openTasks.slice(0, 12),
      highlight_notes: highlightNotes,
      ai_summary: aiSummary,
      mode: 'local_fallback'
    }
  }

  return {
    notes,
    sortedNotes,
    processingSteps,
    isInitialLoading,
    isOffline,
    simulatedOffline,
    isSyncing,
    lastSyncError,
    pendingNotes,
    pendingCount,
    syncHealth,
    allTags,
    init,
    addVoiceNote,
    addTextNote,
    getPlayableAudioUrl,
    toggleOfflineMode,
    triggerSyncNow,
    toggleActionItem,
    addActionItem,
    appendToNote,
    refreshSingleNote,
    fetchNoteActivity,
    updateNoteFields,
    transcribeNote,
    structureNote,
    reprocessNote,
    confirmNoteMerge,
    dismissNoteMerge,
    deleteNote,
    searchNotesSemantic,
    transcribeSpeech,
    askKnowledgeBase,
    fetchRelatedNotes,
    fetchWeeklyDigest,
    onAuthSignedIn,
    onAuthSignedOut
  }
})
