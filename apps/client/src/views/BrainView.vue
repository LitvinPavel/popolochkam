<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { useRouter } from 'vue-router'
import {
  AlertTriangle,
  ArrowUp,
  BookOpen,
  Brain,
  Check,
  Cloud,
  Database,
  FolderPlus,
  History,
  Loader2,
  Menu,
  MessageSquarePlus,
  Mic,
  Pause,
  Pencil,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  Save,
  Sparkles,
  Trash2,
  Volume2,
  X
} from 'lucide-vue-next'
import { useToast } from '@/composables/useToast'
import { RecorderService } from '@/services/audio/RecorderService'
import {
  brainApi,
  type BrainCategory,
  type BrainMemoryBackup,
  type BrainMemoryFile,
  type BrainMemorySuggestion,
  type BrainMessage,
  type BrainSyncStatus,
  type BrainThread
} from '@/services/brain/brainApi'
import { humanizeError } from '@/utils/errorMessages'

const router = useRouter()
const toast = useToast()

const categories = ref<BrainCategory[]>([])
const threads = ref<BrainThread[]>([])
const messages = ref<BrainMessage[]>([])
const memoryFiles = ref<BrainMemoryFile[]>([])

const activeCategoryId = shallowRef<string | null>(null)
const activeThreadId = shallowRef<string | null>(null)
const activePanel = shallowRef<'chat' | 'memory'>('chat')
const sidebarOpen = shallowRef(false)
const useNotesContext = shallowRef(true)

const loadingInitial = shallowRef(false)
const loadingMessages = shallowRef(false)
const sending = shallowRef(false)
const composerText = shallowRef('')
const scrollContainer = ref<HTMLElement | null>(null)

// Category modal/form
const showCatForm = shallowRef(false)
const editingCatId = shallowRef<string | null>(null)
const catName = shallowRef('')
const catPrompt = shallowRef('')
const savingCat = shallowRef(false)

// Thread rename state
const editingThreadId = shallowRef<string | null>(null)
const editingThreadTitle = shallowRef('')

// Memory editor state
const selectedMemoryId = shallowRef<string | null>(null)
const memSlug = shallowRef('')
const memTitle = shallowRef('')
const memDescription = shallowRef('')
const memContent = shallowRef('')
const isCreatingMemory = shallowRef(false)
const savingMemory = shallowRef(false)
const savedSuggestionKeys = ref<Set<string>>(new Set())

// Google Drive sync state
const syncStatus = ref<BrainSyncStatus | null>(null)
const syncingNow = shallowRef(false)
const showBackupsModal = shallowRef(false)
const backupsLoading = shallowRef(false)
const backupsList = ref<BrainMemoryBackup[]>([])
const restoringBackupId = shallowRef<string | null>(null)

// Progressive response reveal state
const streamingMessageId = shallowRef<string | null>(null)
const streamingText = shallowRef('')
let streamTimer: number | null = null

// TTS state + per-chat audio cache (survives pauses & call interruptions)
const SILENT_WAV_DATA_URL =
  'data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA='
const playingMessageId = shallowRef<string | null>(null)
const pausedMessageId = shallowRef<string | null>(null)
const ttsLoadingId = shallowRef<string | null>(null)
const ttsCache = new Map<string, { url: string; model: string }>()
const ttsInflight = new Map<string, Promise<{ url: string; model: string } | null>>()
let currentAudio: HTMLAudioElement | null = null
let currentAudioMessageId: string | null = null

const activeTtsMessage = computed(() => {
  const id = playingMessageId.value || pausedMessageId.value || ttsLoadingId.value
  if (!id) return null
  return messages.value.find((m) => m.id === id) ?? null
})

function memoryFileName(slug: string): string {
  const parts = (slug || '').split('/')
  return parts[parts.length - 1] || slug
}

function ensureAudioElement(): HTMLAudioElement {
  if (!currentAudio) {
    const audio = new Audio()
    audio.preload = 'auto'
    audio.addEventListener('play', () => {
      if (currentAudioMessageId) {
        playingMessageId.value = currentAudioMessageId
        pausedMessageId.value = null
      }
    })
    audio.addEventListener('pause', () => {
      if (currentAudioMessageId && !audio.ended) {
        playingMessageId.value = null
        if (audio.currentTime > 0 && audio.currentTime < (audio.duration || Infinity)) {
          pausedMessageId.value = currentAudioMessageId
        }
      }
    })
    audio.addEventListener('ended', () => {
      if (currentAudioMessageId) {
        playingMessageId.value = null
        pausedMessageId.value = null
        audio.currentTime = 0
      }
    })
    audio.addEventListener('error', () => {
      if (currentAudioMessageId) {
        stopAudioPlayback(true)
      }
    })
    currentAudio = audio
  }
  return currentAudio
}

function unlockAudioForAutoplay() {
  try {
    const audio = ensureAudioElement()
    if (!playingMessageId.value) {
      audio.src = SILENT_WAV_DATA_URL
      audio.muted = true
      const p = audio.play()
      if (p && typeof p.then === 'function') {
        p.then(() => {
          audio.pause()
          audio.currentTime = 0
          audio.muted = false
        }).catch(() => {
          audio.muted = false
        })
      } else {
        audio.muted = false
      }
    }
  } catch {
    // ignore autoplay unlock failures
  }
}

// Voice recording state
const recorder = new RecorderService()
const isRecording = shallowRef(false)
const transcribingAudio = shallowRef(false)
const recordingSeconds = shallowRef(0)
let recordingTimer: number | null = null

const activeCategory = computed(() =>
  categories.value.find((c) => c.id === activeCategoryId.value) ?? null
)
const activeThread = computed(() =>
  threads.value.find((t) => t.id === activeThreadId.value) ?? null
)
const filteredThreads = computed(() =>
  activeCategoryId.value
    ? threads.value.filter((t) => t.category_id === activeCategoryId.value)
    : threads.value
)
const selectedMemory = computed(() =>
  memoryFiles.value.find((m) => m.id === selectedMemoryId.value) ?? null
)

function stopStreaming() {
  if (streamTimer !== null) {
    window.clearTimeout(streamTimer)
    streamTimer = null
  }
  streamingMessageId.value = null
  streamingText.value = ''
}

function getDisplayedContent(msg: BrainMessage): string {
  if (streamingMessageId.value === msg.id) {
    return streamingText.value
  }
  return msg.content
}

function startProgressiveReveal(msg: BrainMessage) {
  stopStreaming()
  const full = msg.content || ''
  if (full.length <= 40) {
    void scrollToBottom()
    return
  }
  streamingMessageId.value = msg.id
  streamingText.value = ''
  const totalSteps = Math.min(75, Math.max(12, Math.ceil(full.length / 45)))
  const stepSize = Math.max(16, Math.ceil(full.length / totalSteps))
  let cursor = 0

  const tick = () => {
    if (streamingMessageId.value !== msg.id) return
    cursor = Math.min(full.length, cursor + stepSize)
    streamingText.value = full.slice(0, cursor)
    void scrollToBottom()
    if (cursor < full.length) {
      streamTimer = window.setTimeout(tick, 22)
    } else {
      stopStreaming()
      void scrollToBottom()
    }
  }
  tick()
}

function stopAudioPlayback(resetPosition = true) {
  if (currentAudio) {
    try {
      currentAudio.pause()
      if (resetPosition) {
        currentAudio.currentTime = 0
      }
    } catch {
      // ignore audio state errors
    }
    if (resetPosition) {
      currentAudioMessageId = null
    }
  }
  playingMessageId.value = null
  if (resetPosition) {
    pausedMessageId.value = null
  }
}

function clearTtsCache() {
  stopAudioPlayback(true)
  for (const entry of ttsCache.values()) {
    URL.revokeObjectURL(entry.url)
  }
  ttsCache.clear()
  ttsInflight.clear()
}

function clearRecordingTimer() {
  if (recordingTimer !== null) {
    window.clearInterval(recordingTimer)
    recordingTimer = null
  }
}

onBeforeUnmount(() => {
  stopStreaming()
  clearTtsCache()
  clearRecordingTimer()
  if (isRecording.value) {
    void recorder.cancel()
    isRecording.value = false
  }
})

async function scrollToBottom() {
  await nextTick()
  if (scrollContainer.value) {
    scrollContainer.value.scrollTop = scrollContainer.value.scrollHeight
  }
}

async function loadInitial() {
  loadingInitial.value = true
  try {
    const [cats, allThreads, mems] = await Promise.all([
      brainApi.listCategories(),
      brainApi.listThreads(),
      brainApi.listMemory()
    ])
    categories.value = cats
    threads.value = allThreads
    memoryFiles.value = mems
    if (!selectedMemoryId.value && mems.length > 0) {
      selectMemoryFile(mems[0])
    }
    if (!activeCategoryId.value && cats.length > 0) {
      activeCategoryId.value = cats[0].id
      const firstThread = allThreads.find((t) => t.category_id === cats[0].id)
      if (firstThread) {
        await openThread(firstThread.id)
      }
    }
  } catch (err) {
    toast.error(humanizeError(err, 'Не удалось загрузить Second Brain.'))
  } finally {
    loadingInitial.value = false
  }
}

onMounted(() => {
  void loadInitial()
})

function openNewCategoryForm() {
  editingCatId.value = null
  catName.value = ''
  catPrompt.value = ''
  showCatForm.value = true
}

function openEditCategoryForm(cat: BrainCategory) {
  editingCatId.value = cat.id
  catName.value = cat.name
  catPrompt.value = cat.system_prompt
  showCatForm.value = true
}

async function submitCategoryForm() {
  const name = catName.value.trim()
  if (!name || savingCat.value) return
  savingCat.value = true
  try {
    if (editingCatId.value) {
      const updated = await brainApi.updateCategory(editingCatId.value, {
        name,
        system_prompt: catPrompt.value.trim()
      })
      const idx = categories.value.findIndex((c) => c.id === updated.id)
      if (idx !== -1) categories.value[idx] = updated
      toast.success('Категория обновлена')
    } else {
      const created = await brainApi.createCategory(name, catPrompt.value.trim())
      categories.value.push(created)
      activeCategoryId.value = created.id
      activeThreadId.value = null
      messages.value = []
      toast.success('Категория создана')
    }
    showCatForm.value = false
  } catch (err) {
    toast.error(humanizeError(err, 'Не удалось сохранить категорию.'))
  } finally {
    savingCat.value = false
  }
}

async function removeCategory(cat: BrainCategory) {
  if (!window.confirm(`Удалить категорию «${cat.name}» и все её чаты?`)) return
  try {
    await brainApi.deleteCategory(cat.id)
    categories.value = categories.value.filter((c) => c.id !== cat.id)
    threads.value = threads.value.filter((t) => t.category_id !== cat.id)
    if (activeCategoryId.value === cat.id) {
      activeCategoryId.value = categories.value[0]?.id ?? null
      activeThreadId.value = null
      messages.value = []
    }
    toast.success('Категория удалена')
  } catch (err) {
    toast.error(humanizeError(err, 'Не удалось удалить категорию.'))
  }
}

async function selectCategory(catId: string) {
  activeCategoryId.value = catId
  activePanel.value = 'chat'
  const firstThread = threads.value.find((t) => t.category_id === catId)
  if (firstThread) {
    await openThread(firstThread.id)
  } else {
    activeThreadId.value = null
    messages.value = []
  }
}

async function createNewThread() {
  if (!activeCategoryId.value) {
    openNewCategoryForm()
    return
  }
  try {
    const created = await brainApi.createThread(activeCategoryId.value, 'Новый чат')
    threads.value.unshift(created)
    activeThreadId.value = created.id
    activePanel.value = 'chat'
    messages.value = []
    sidebarOpen.value = false
  } catch (err) {
    toast.error(humanizeError(err, 'Не удалось создать чат.'))
  }
}

async function openThread(threadId: string) {
  if (activeThreadId.value !== threadId) {
    clearTtsCache()
    stopStreaming()
  }
  activeThreadId.value = threadId
  activePanel.value = 'chat'
  sidebarOpen.value = false
  loadingMessages.value = true
  try {
    messages.value = await brainApi.listMessages(threadId)
    await scrollToBottom()
  } catch (err) {
    toast.error(humanizeError(err, 'Не удалось загрузить историю чата.'))
  } finally {
    loadingMessages.value = false
  }
}

function startRenameThread(t: BrainThread) {
  editingThreadId.value = t.id
  editingThreadTitle.value = t.title
}

async function saveRenameThread(t: BrainThread) {
  const title = editingThreadTitle.value.trim()
  if (!title) {
    editingThreadId.value = null
    return
  }
  try {
    const updated = await brainApi.updateThread(t.id, title)
    const idx = threads.value.findIndex((item) => item.id === t.id)
    if (idx !== -1) threads.value[idx] = updated
  } catch (err) {
    toast.error(humanizeError(err, 'Не удалось переименовать чат.'))
  } finally {
    editingThreadId.value = null
  }
}

async function removeThread(t: BrainThread) {
  if (!window.confirm(`Удалить чат «${t.title}»?`)) return
  try {
    await brainApi.deleteThread(t.id)
    threads.value = threads.value.filter((item) => item.id !== t.id)
    if (activeThreadId.value === t.id) {
      activeThreadId.value = null
      messages.value = []
      stopStreaming()
      clearTtsCache()
    }
    toast.success('Чат удалён')
  } catch (err) {
    toast.error(humanizeError(err, 'Не удалось удалить чат.'))
  }
}

async function handleSend(overrideText?: string, inputMode: 'text' | 'audio' = 'text') {
  const text = (overrideText ?? composerText.value).trim()
  if (!text || sending.value) return

  if (!activeCategoryId.value) {
    try {
      const cat = await brainApi.createCategory('Общее', '')
      categories.value.push(cat)
      activeCategoryId.value = cat.id
    } catch (err) {
      toast.error(humanizeError(err, 'Создайте категорию, чтобы начать чат.'))
      return
    }
  }

  if (!activeThreadId.value) {
    try {
      const created = await brainApi.createThread(activeCategoryId.value, 'Новый чат')
      threads.value.unshift(created)
      activeThreadId.value = created.id
    } catch (err) {
      toast.error(humanizeError(err, 'Не удалось создать чат.'))
      return
    }
  }

  const targetThreadId = activeThreadId.value
  const tempUserId = `temp-user-${Date.now()}`
  const optimisticMsg: BrainMessage = {
    id: tempUserId,
    thread_id: targetThreadId,
    role: 'user',
    content: text,
    meta: { input_mode: inputMode },
    created_at: new Date().toISOString()
  }
  if (overrideText === undefined) {
    composerText.value = ''
  }
  messages.value.push(optimisticMsg)
  await scrollToBottom()

  sending.value = true
  try {
    const res = await brainApi.sendMessage(
      targetThreadId,
      text,
      useNotesContext.value,
      inputMode
    )
    const tempIdx = messages.value.findIndex((m) => m.id === tempUserId)
    if (tempIdx !== -1) {
      messages.value.splice(tempIdx, 1, res.user_message)
    } else {
      messages.value.push(res.user_message)
    }
    messages.value.push(res.assistant_message)
    const idx = threads.value.findIndex((t) => t.id === targetThreadId)
    if (idx !== -1) {
      threads.value[idx] = {
        ...threads.value[idx],
        title: res.thread_title,
        message_count: threads.value[idx].message_count + 2,
        updated_at: res.assistant_message.created_at
      }
      const [moved] = threads.value.splice(idx, 1)
      threads.value.unshift(moved)
    }
    startProgressiveReveal(res.assistant_message)
    preloadTts(res.assistant_message)
    if (inputMode === 'audio') {
      void playMessageTts(res.assistant_message, true)
    }
  } catch (err) {
    messages.value = messages.value.filter((m) => m.id !== tempUserId)
    if (overrideText === undefined) {
      composerText.value = text
    }
    toast.error(humanizeError(err, 'Не удалось получить ответ AI.'))
  } finally {
    sending.value = false
  }
}

function handleComposerKeydown(e: KeyboardEvent) {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault()
    void handleSend()
  }
}

function suggestionKey(msgId: string, idx: number): string {
  return `${msgId}:${idx}`
}

async function applyMemorySuggestion(msgId: string, idx: number, sug: BrainMemorySuggestion) {
  const key = suggestionKey(msgId, idx)
  try {
    await brainApi.upsertMemory({
      slug: sug.slug,
      title: sug.title,
      description: sug.description,
      content: sug.content_append,
      append: true
    })
    savedSuggestionKeys.value = new Set([...savedSuggestionKeys.value, key])
    memoryFiles.value = await brainApi.listMemory()
    toast.success(`Сохранено в память: ${sug.slug}`)
  } catch (err) {
    toast.error(humanizeError(err, 'Не удалось сохранить в память.'))
  }
}

async function fetchOrGetTts(
  msg: BrainMessage,
  silent = false
): Promise<{ url: string; model: string } | null> {
  const cached = ttsCache.get(msg.id)
  if (cached) return cached

  const existing = ttsInflight.get(msg.id)
  if (existing) return existing

  const promise = (async () => {
    try {
      const { blob, model } = await brainApi.synthesizeTts(msg.content)
      const url = URL.createObjectURL(blob)
      const entry = { url, model }
      ttsCache.set(msg.id, entry)
      return entry
    } catch (err) {
      if (!silent) {
        toast.error(humanizeError(err, 'Не удалось озвучить ответ.'))
      }
      return null
    } finally {
      ttsInflight.delete(msg.id)
    }
  })()

  ttsInflight.set(msg.id, promise)
  return promise
}

function preloadTts(msg: BrainMessage) {
  if (!msg.content?.trim() || ttsCache.has(msg.id) || ttsInflight.has(msg.id)) return
  void fetchOrGetTts(msg, true)
}

async function playMessageTts(msg: BrainMessage, silent = false) {
  const audio = ensureAudioElement()
  if (currentAudioMessageId === msg.id && pausedMessageId.value === msg.id) {
    try {
      await audio.play()
      return
    } catch (err) {
      if (!silent) {
        toast.error(humanizeError(err, 'Не удалось продолжить воспроизведение.'))
      }
      return
    }
  }

  stopAudioPlayback(true)
  currentAudioMessageId = msg.id
  if (!ttsCache.has(msg.id)) {
    ttsLoadingId.value = msg.id
  }
  try {
    const entry = await fetchOrGetTts(msg, silent)
    if (!entry || currentAudioMessageId !== msg.id) return
    audio.muted = false
    audio.src = entry.url
    audio.currentTime = 0
    await audio.play()
  } catch (err) {
    if (!silent) {
      toast.error(humanizeError(err, 'Не удалось воспроизвести аудио.'))
    }
  } finally {
    if (ttsLoadingId.value === msg.id) {
      ttsLoadingId.value = null
    }
  }
}

async function toggleTts(msg: BrainMessage) {
  if (playingMessageId.value === msg.id && currentAudio) {
    currentAudio.pause()
    return
  }
  await playMessageTts(msg, false)
}

function stopTtsMessage(msg: BrainMessage) {
  if (currentAudioMessageId === msg.id) {
    stopAudioPlayback(true)
  }
}

function formatDuration(sec: number): string {
  const m = Math.floor(sec / 60)
  const s = sec % 60
  return `${m}:${String(s).padStart(2, '0')}`
}

async function toggleRecording() {
  if (transcribingAudio.value || sending.value) return
  if (isRecording.value) {
    await stopAndSendRecording()
    return
  }
  try {
    stopAudioPlayback(false)
    await recorder.start()
    isRecording.value = true
    recordingSeconds.value = 0
    clearRecordingTimer()
    recordingTimer = window.setInterval(() => {
      recordingSeconds.value += 1
    }, 1000)
  } catch (err) {
    toast.error(humanizeError(err, 'Не удалось начать запись аудио.'))
  }
}

async function cancelRecording() {
  clearRecordingTimer()
  isRecording.value = false
  recordingSeconds.value = 0
  await recorder.cancel()
}

async function stopAndSendRecording() {
  clearRecordingTimer()
  isRecording.value = false
  unlockAudioForAutoplay()

  if (!activeCategoryId.value) {
    try {
      const cat = await brainApi.createCategory('Общее', '')
      categories.value.push(cat)
      activeCategoryId.value = cat.id
    } catch (err) {
      toast.error(humanizeError(err, 'Создайте категорию, чтобы начать чат.'))
      recordingSeconds.value = 0
      return
    }
  }
  if (!activeThreadId.value) {
    try {
      const created = await brainApi.createThread(activeCategoryId.value, 'Новый чат')
      threads.value.unshift(created)
      activeThreadId.value = created.id
    } catch (err) {
      toast.error(humanizeError(err, 'Не удалось создать чат.'))
      recordingSeconds.value = 0
      return
    }
  }

  const targetThreadId = activeThreadId.value
  const tempUserId = `temp-audio-${Date.now()}`
  messages.value.push({
    id: tempUserId,
    thread_id: targetThreadId,
    role: 'user',
    content: '🎤 Голосовое сообщение…',
    meta: { input_mode: 'audio' },
    created_at: new Date().toISOString()
  })
  await scrollToBottom()

  sending.value = true
  try {
    const recorded = await recorder.stop()
    const ext = recorded.mimeType.includes('ogg')
      ? 'ogg'
      : recorded.mimeType.includes('mp4')
        ? 'm4a'
        : 'webm'
    const res = await brainApi.sendAudioMessage(
      targetThreadId,
      recorded.blob,
      `brain-voice.${ext}`,
      useNotesContext.value
    )
    const tempIdx = messages.value.findIndex((m) => m.id === tempUserId)
    if (tempIdx !== -1) {
      messages.value.splice(tempIdx, 1, res.user_message)
    } else {
      messages.value.push(res.user_message)
    }
    messages.value.push(res.assistant_message)
    const idx = threads.value.findIndex((t) => t.id === targetThreadId)
    if (idx !== -1) {
      threads.value[idx] = {
        ...threads.value[idx],
        title: res.thread_title,
        message_count: threads.value[idx].message_count + 2,
        updated_at: res.assistant_message.created_at
      }
      const [moved] = threads.value.splice(idx, 1)
      threads.value.unshift(moved)
    }
    startProgressiveReveal(res.assistant_message)
    preloadTts(res.assistant_message)
    void playMessageTts(res.assistant_message, true)
  } catch (err) {
    messages.value = messages.value.filter((m) => m.id !== tempUserId)
    toast.error(humanizeError(err, 'Не удалось обработать голосовое сообщение.'))
  } finally {
    sending.value = false
    recordingSeconds.value = 0
  }
}

// Memory panel functions
async function loadSyncStatus() {
  try {
    syncStatus.value = await brainApi.getSyncStatus()
  } catch {
    // non-fatal status check
  }
}

async function runManualSync() {
  if (syncingNow.value) return
  syncingNow.value = true
  try {
    const res = await brainApi.syncMemoryNow()
    syncStatus.value = res
    memoryFiles.value = await brainApi.listMemory()
    if (selectedMemoryId.value) {
      const fresh = memoryFiles.value.find((m) => m.id === selectedMemoryId.value)
      if (fresh) selectMemoryFile(fresh)
    } else if (memoryFiles.value.length > 0) {
      selectMemoryFile(memoryFiles.value[0])
    }
    if (res.last_status === 'ok') {
      const s = res.last_summary || {}
      toast.success(
        `Синхронизация завершена: ↓ ${s.pulled ?? 0} · ↑ ${s.pushed ?? 0}${s.conflicts ? ` · ⚠ ${s.conflicts}` : ''}`
      )
    } else if (res.last_status === 'skipped') {
      toast.info(res.last_error || 'Синхронизация с Google Диском не настроена')
    } else if (res.last_error) {
      toast.error(res.last_error)
    }
  } catch (err) {
    toast.error(humanizeError(err, 'Не удалось выполнить синхронизацию.'))
  } finally {
    syncingNow.value = false
  }
}

async function openBackupsModal(file: BrainMemoryFile) {
  showBackupsModal.value = true
  backupsLoading.value = true
  backupsList.value = []
  try {
    backupsList.value = await brainApi.listMemoryBackups(file.id)
  } catch (err) {
    toast.error(humanizeError(err, 'Не удалось загрузить резервные копии.'))
  } finally {
    backupsLoading.value = false
  }
}

async function restoreBackup(backup: BrainMemoryBackup) {
  const file = selectedMemory.value
  if (!file || restoringBackupId.value) return
  if (!window.confirm('Восстановить эту версию? Текущая версия будет сохранена в резервные копии.')) {
    return
  }
  restoringBackupId.value = backup.id
  try {
    const updated = await brainApi.restoreMemoryBackup(file.id, backup.id)
    memoryFiles.value = await brainApi.listMemory()
    const fresh = memoryFiles.value.find((m) => m.id === updated.id) ?? updated
    selectMemoryFile(fresh)
    showBackupsModal.value = false
    toast.success('Версия восстановлена')
  } catch (err) {
    toast.error(humanizeError(err, 'Не удалось восстановить версию.'))
  } finally {
    restoringBackupId.value = null
  }
}

function formatSyncTime(iso: string | null | undefined): string {
  if (!iso) return 'ещё не выполнялась'
  const dt = new Date(iso)
  if (Number.isNaN(dt.getTime())) return iso
  return dt.toLocaleString('ru-RU', {
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit'
  })
}

function syncBadgeLabel(status: string | undefined): string {
  if (status === 'synced') return 'Drive'
  if (status === 'pending_push') return 'ожидает'
  if (status === 'conflict') return 'конфликт'
  return 'локально'
}

function openMemoryPanel() {
  activePanel.value = 'memory'
  sidebarOpen.value = false
  void loadSyncStatus()
  if (memoryFiles.value.length === 0) {
    void brainApi.listMemory().then((list) => {
      memoryFiles.value = list
      if (list.length > 0 && !selectedMemoryId.value) selectMemoryFile(list[0])
    })
  }
}

function selectMemoryFile(file: BrainMemoryFile) {
  isCreatingMemory.value = false
  selectedMemoryId.value = file.id
  memSlug.value = file.slug
  memTitle.value = file.title
  memDescription.value = file.description
  memContent.value = file.content
}

function startNewMemoryFile() {
  isCreatingMemory.value = true
  selectedMemoryId.value = null
  memSlug.value = 'topics/'
  memTitle.value = ''
  memDescription.value = ''
  memContent.value = ''
}

async function saveMemoryEditor() {
  if (savingMemory.value) return
  if (!memTitle.value.trim() || !memSlug.value.trim()) {
    toast.error('Укажите путь (slug) и название файла.')
    return
  }
  savingMemory.value = true
  try {
    if (isCreatingMemory.value || !selectedMemoryId.value) {
      const saved = await brainApi.upsertMemory({
        slug: memSlug.value.trim(),
        title: memTitle.value.trim(),
        description: memDescription.value.trim(),
        content: memContent.value,
        append: false
      })
      memoryFiles.value = await brainApi.listMemory()
      const fresh = memoryFiles.value.find((m) => m.id === saved.id) ?? saved
      selectMemoryFile(fresh)
      toast.success('Файл памяти сохранён')
    } else {
      await brainApi.updateMemory(selectedMemoryId.value, {
        slug: selectedMemory.value?.is_index ? undefined : memSlug.value.trim(),
        title: memTitle.value.trim(),
        description: memDescription.value.trim(),
        content: memContent.value
      })
      memoryFiles.value = await brainApi.listMemory()
      const fresh = memoryFiles.value.find((m) => m.id === selectedMemoryId.value)
      if (fresh) selectMemoryFile(fresh)
      toast.success('Память обновлена')
    }
  } catch (err) {
    toast.error(humanizeError(err, 'Не удалось сохранить файл памяти.'))
  } finally {
    savingMemory.value = false
  }
}

async function removeSelectedMemory() {
  const file = selectedMemory.value
  if (!file || file.is_index) return
  if (!window.confirm(`Удалить файл памяти «${file.slug}»?`)) return
  try {
    await brainApi.deleteMemory(file.id)
    memoryFiles.value = await brainApi.listMemory()
    if (memoryFiles.value.length > 0) selectMemoryFile(memoryFiles.value[0])
    toast.success('Файл памяти удалён')
  } catch (err) {
    toast.error(humanizeError(err, 'Не удалось удалить файл памяти.'))
  }
}

function openAppNote(noteId: string) {
  void router.push({ name: 'note-detail', params: { id: noteId } })
}
</script>

<template>
  <main class="brain-page">
    <div v-if="sidebarOpen" class="sidebar-backdrop" @click="sidebarOpen = false" />

    <aside class="brain-sidebar" :class="{ 'brain-sidebar--open': sidebarOpen }">
      <div class="sidebar-head">
        <div class="sidebar-brand">
          <Brain :size="18" class="accent-icon" />
          <span>Second Brain</span>
        </div>
        <button
          type="button"
          class="icon-mini-btn mobile-only"
          aria-label="Закрыть меню"
          @click="sidebarOpen = false"
        >
          <X :size="16" />
        </button>
      </div>

      <button
        type="button"
        class="memory-switch-btn"
        :class="{ 'memory-switch-btn--active': activePanel === 'memory' }"
        @click="openMemoryPanel"
      >
        <Database :size="15" />
        <span>Память (index.md + {{ Math.max(0, memoryFiles.length - 1) }})</span>
      </button>

      <div class="sidebar-section-head">
        <span>Категории</span>
        <button
          type="button"
          class="icon-mini-btn"
          title="Новая категория"
          aria-label="Новая категория"
          @click="openNewCategoryForm"
        >
          <FolderPlus :size="15" />
        </button>
      </div>

      <div class="categories-list">
        <div v-if="categories.length === 0" class="sidebar-empty">
          Создайте первую категорию (например, «Код», «Планы», «Идеи»).
        </div>
        <div
          v-for="cat in categories"
          :key="cat.id"
          class="cat-row"
          :class="{ 'cat-row--active': activeCategoryId === cat.id && activePanel === 'chat' }"
        >
          <button type="button" class="cat-btn" @click="selectCategory(cat.id)">
            <span class="cat-name">{{ cat.name }}</span>
            <span class="cat-count">{{ cat.thread_count }}</span>
          </button>
          <div class="row-actions">
            <button
              type="button"
              class="icon-mini-btn"
              title="Настроить категорию"
              @click.stop="openEditCategoryForm(cat)"
            >
              <Pencil :size="12" />
            </button>
            <button
              type="button"
              class="icon-mini-btn icon-mini-btn--danger"
              title="Удалить категорию"
              @click.stop="removeCategory(cat)"
            >
              <Trash2 :size="12" />
            </button>
          </div>
        </div>
      </div>

      <div class="sidebar-section-head">
        <span>Чаты</span>
        <button
          type="button"
          class="icon-mini-btn"
          title="Новый чат"
          aria-label="Новый чат"
          @click="createNewThread"
        >
          <MessageSquarePlus :size="15" />
        </button>
      </div>

      <div class="threads-list">
        <div v-if="filteredThreads.length === 0" class="sidebar-empty">
          Нет чатов в этой категории.
        </div>
        <div
          v-for="t in filteredThreads"
          :key="t.id"
          class="thread-row"
          :class="{ 'thread-row--active': activeThreadId === t.id && activePanel === 'chat' }"
        >
          <template v-if="editingThreadId === t.id">
            <input
              v-model="editingThreadTitle"
              type="text"
              class="thread-rename-input"
              @keydown.enter.prevent="saveRenameThread(t)"
              @keydown.esc="editingThreadId = null"
              @blur="saveRenameThread(t)"
            />
          </template>
          <template v-else>
            <button type="button" class="thread-btn" @click="openThread(t.id)">
              <span class="thread-title">{{ t.title }}</span>
            </button>
            <div class="row-actions">
              <button
                type="button"
                class="icon-mini-btn"
                title="Переименовать"
                @click.stop="startRenameThread(t)"
              >
                <Pencil :size="12" />
              </button>
              <button
                type="button"
                class="icon-mini-btn icon-mini-btn--danger"
                title="Удалить чат"
                @click.stop="removeThread(t)"
              >
                <Trash2 :size="12" />
              </button>
            </div>
          </template>
        </div>
      </div>
    </aside>

    <section class="brain-main">
      <header class="brain-topbar">
        <div class="topbar-left">
          <button
            type="button"
            class="icon-mini-btn mobile-only"
            aria-label="Открыть категории и чаты"
            @click="sidebarOpen = true"
          >
            <Menu :size="18" />
          </button>
          <h1 class="topbar-title">
            {{
              activePanel === 'memory'
                ? 'Память Second Brain'
                : activeThread?.title || activeCategory?.name || 'Second Brain'
            }}
          </h1>
        </div>

        <div class="topbar-right">
          <label v-if="activePanel === 'chat'" class="notes-toggle" title="Подключать релевантные заметки из «По полочкам»">
            <input v-model="useNotesContext" type="checkbox" />
            <span>Заметки</span>
          </label>
          <button
            v-if="activePanel === 'chat'"
            type="button"
            class="topbar-action-btn"
            @click="createNewThread"
          >
            <Plus :size="14" />
            <span>Новый чат</span>
          </button>
          <button
            v-else
            type="button"
            class="topbar-action-btn"
            @click="activePanel = 'chat'"
          >
            <Sparkles :size="14" />
            <span>К чату</span>
          </button>
        </div>
      </header>

      <!-- MEMORY PANEL -->
      <div v-if="activePanel === 'memory'" class="memory-pane">
        <div class="sync-bar">
          <div class="sync-bar-info">
            <Cloud :size="14" class="sync-icon" />
            <template v-if="syncStatus && !syncStatus.configured">
              <span class="sync-text sync-text--muted">Google Диск не настроен</span>
            </template>
            <template v-else-if="syncStatus">
              <span
                class="sync-dot"
                :class="`sync-dot--${syncStatus.last_status}`"
              />
              <span class="sync-text">
                Последняя синхронизация: <strong>{{ formatSyncTime(syncStatus.last_sync_at) }}</strong>
              </span>
              <span
                v-if="syncStatus.last_status === 'ok' && syncStatus.last_summary"
                class="sync-counts"
              >
                ↓ {{ syncStatus.last_summary.pulled ?? 0 }} · ↑ {{ syncStatus.last_summary.pushed ?? 0 }}
                <template v-if="syncStatus.last_summary.conflicts">
                  · ⚠ {{ syncStatus.last_summary.conflicts }}
                </template>
              </span>
              <span
                v-if="syncStatus.last_error"
                class="sync-error"
                :title="syncStatus.last_error"
              >
                <AlertTriangle :size="12" />
                {{ syncStatus.last_error }}
              </span>
            </template>
            <span v-else class="sync-text sync-text--muted">Проверка статуса…</span>
          </div>
          <button
            type="button"
            class="topbar-action-btn"
            :disabled="syncingNow || (syncStatus !== null && !syncStatus.configured)"
            @click="runManualSync"
          >
            <RefreshCw :size="13" :class="{ 'spin-icon': syncingNow }" />
            <span>{{ syncingNow ? 'Синхронизация…' : 'Синхронизировать сейчас' }}</span>
          </button>
        </div>

        <div class="memory-workspace">
          <div class="memory-files-col">
            <div class="memory-files-head">
              <span>Файлы</span>
              <button type="button" class="topbar-action-btn" @click="startNewMemoryFile">
                <Plus :size="13" />
                <span>Новый</span>
              </button>
            </div>
            <button
              v-for="file in memoryFiles"
              :key="file.id"
              type="button"
              class="memory-file-item"
              :class="{ 'memory-file-item--active': !isCreatingMemory && selectedMemoryId === file.id }"
              @click="selectMemoryFile(file)"
            >
              <span class="mf-slug">{{ file.slug }}</span>
              <span class="mf-title">{{ file.title }}</span>
              <div class="mf-badges">
                <span v-if="file.is_index" class="mf-badge">index</span>
                <span
                  class="mf-sync-badge"
                  :class="`mf-sync-badge--${file.sync_status || 'local'}`"
                  :title="file.sync_error || undefined"
                >
                  {{ syncBadgeLabel(file.sync_status) }}
                </span>
              </div>
            </button>
          </div>

          <div class="memory-editor-col">
            <div
              v-if="selectedMemory?.sync_error"
              class="mem-conflict-banner"
            >
              <AlertTriangle :size="14" />
              <span>{{ selectedMemory.sync_error }}</span>
            </div>
            <div class="mem-form-grid">
              <label class="mem-field">
                <span>Путь (slug)</span>
                <input
                  v-model="memSlug"
                  type="text"
                  :disabled="!isCreatingMemory && Boolean(selectedMemory?.is_index)"
                  placeholder="topics/my_project.md"
                />
              </label>
              <label class="mem-field">
                <span>Название</span>
                <input v-model="memTitle" type="text" placeholder="Краткое название темы" />
              </label>
            </div>
            <label class="mem-field">
              <span>Описание (для оглавления в index.md)</span>
              <input
                v-model="memDescription"
                type="text"
                placeholder="Одно предложение — о чём этот файл"
              />
            </label>
            <label class="mem-field mem-field--grow">
              <span>Содержимое (Markdown)</span>
              <textarea
                v-model="memContent"
                class="mem-textarea"
                placeholder="Факты, решения, правила и контекст…"
              />
            </label>

            <div class="mem-editor-actions">
              <div class="mem-actions-left">
                <button
                  v-if="!isCreatingMemory && selectedMemory && !selectedMemory.is_index"
                  type="button"
                  class="btn-danger-ghost"
                  @click="removeSelectedMemory"
                >
                  <Trash2 :size="14" />
                  <span>Удалить</span>
                </button>
                <button
                  v-if="!isCreatingMemory && selectedMemory && ((selectedMemory.backup_count ?? 0) > 0 || selectedMemory.sync_status === 'conflict')"
                  type="button"
                  class="topbar-action-btn"
                  @click="openBackupsModal(selectedMemory)"
                >
                  <History :size="13" />
                  <span>Бэкапы ({{ selectedMemory.backup_count ?? 0 }})</span>
                </button>
              </div>
              <button
                type="button"
                class="btn-primary"
                :disabled="savingMemory"
                @click="saveMemoryEditor"
              >
                <Loader2 v-if="savingMemory" :size="14" class="spin-icon" />
                <Save v-else :size="14" />
                <span>Сохранить</span>
              </button>
            </div>
          </div>
        </div>
      </div>

      <!-- CHAT PANEL -->
      <template v-else>
        <div ref="scrollContainer" class="chat-scroll">
          <div v-if="loadingInitial || loadingMessages" class="chat-center-muted">
            <Loader2 :size="20" class="spin-icon" />
            <span>Загрузка…</span>
          </div>

          <div v-else-if="messages.length === 0" class="chat-empty">
            <div class="chat-empty-badge">
              <Brain :size="24" />
            </div>
            <h2>Личный Second Brain</h2>
            <p>
              Свободный чат с памятью <code>index.md</code> + чанки и контекстом ваших заметок.
              Можно писать текстом или отправлять голосовые — ответ озвучится автоматически.
            </p>
          </div>

          <div v-else class="chat-thread">
            <div
              v-for="msg in messages"
              :key="msg.id"
              class="msg-row"
              :class="`msg-row--${msg.role}`"
            >
              <div v-if="msg.role === 'assistant'" class="msg-avatar" aria-hidden="true">
                <Sparkles :size="14" />
              </div>

              <div class="msg-bubble">
                <p class="msg-content">{{ msg.role === 'assistant' ? getDisplayedContent(msg) : msg.content }}</p>

                <div v-if="msg.role === 'assistant'" class="msg-footer">
                  <div class="msg-meta-pills">
                    <button
                      type="button"
                      class="tts-btn"
                      :class="{
                        'tts-btn--playing': playingMessageId === msg.id,
                        'tts-btn--paused': pausedMessageId === msg.id
                      }"
                      :disabled="ttsLoadingId === msg.id"
                      :title="
                        playingMessageId === msg.id
                          ? 'Поставить на паузу'
                          : pausedMessageId === msg.id
                            ? 'Продолжить воспроизведение'
                            : 'Озвучить ответ'
                      "
                      @click="toggleTts(msg)"
                    >
                      <Loader2 v-if="ttsLoadingId === msg.id" :size="13" class="spin-icon" />
                      <Pause v-else-if="playingMessageId === msg.id" :size="12" />
                      <Play v-else-if="pausedMessageId === msg.id" :size="12" />
                      <Volume2 v-else :size="13" />
                      <span>{{
                        playingMessageId === msg.id
                          ? 'Пауза'
                          : pausedMessageId === msg.id
                            ? 'Продолжить'
                            : 'Озвучить'
                      }}</span>
                    </button>

                    <span v-if="msg.meta?.model" class="meta-pill">{{ msg.meta.model }}</span>
                    <span
                      v-for="slug in msg.meta?.used_memory_slugs || []"
                      :key="`${msg.id}-${slug}`"
                      class="meta-pill meta-pill--mem"
                      :title="slug"
                    >
                      <Database :size="10" class="meta-pill-icon" />
                      <span class="meta-pill-text">{{ memoryFileName(slug) }}</span>
                    </span>
                  </div>

                  <div v-if="msg.meta?.used_notes && msg.meta.used_notes.length > 0" class="used-notes">
                    <BookOpen :size="11" />
                    <button
                      v-for="note in msg.meta.used_notes"
                      :key="note.id"
                      type="button"
                      class="note-link-pill"
                      @click="openAppNote(note.id)"
                    >
                      {{ note.title }}
                    </button>
                  </div>

                  <div
                    v-if="msg.meta?.memory_suggestions && msg.meta.memory_suggestions.length > 0"
                    class="mem-suggestions"
                  >
                    <div
                      v-for="(sug, sIdx) in msg.meta.memory_suggestions"
                      :key="suggestionKey(msg.id, sIdx)"
                      class="mem-sug-card"
                    >
                      <div class="mem-sug-info">
                        <strong>Сохранить в память ({{ sug.slug }})?</strong>
                        <span>{{ sug.content_append }}</span>
                      </div>
                      <button
                        type="button"
                        class="mem-sug-btn"
                        :disabled="savedSuggestionKeys.has(suggestionKey(msg.id, sIdx))"
                        @click="applyMemorySuggestion(msg.id, sIdx, sug)"
                      >
                        <Check v-if="savedSuggestionKeys.has(suggestionKey(msg.id, sIdx))" :size="13" />
                        <Save v-else :size="13" />
                        <span>{{ savedSuggestionKeys.has(suggestionKey(msg.id, sIdx)) ? 'Сохранено' : 'Сохранить' }}</span>
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            </div>

            <div v-if="sending" class="msg-row msg-row--assistant">
              <div class="msg-avatar">
                <Loader2 :size="14" class="spin-icon" />
              </div>
              <div class="msg-bubble msg-bubble--thinking">Думаю…</div>
            </div>
          </div>
        </div>

        <div v-if="activeTtsMessage" class="tts-floating-wrap">
          <div class="tts-floating-pill">
            <button
              type="button"
              class="tts-floating-toggle"
              :disabled="ttsLoadingId === activeTtsMessage.id"
              :aria-label="playingMessageId === activeTtsMessage.id ? 'Поставить на паузу' : 'Продолжить озвучку'"
              @click="toggleTts(activeTtsMessage)"
            >
              <Loader2 v-if="ttsLoadingId === activeTtsMessage.id" :size="15" class="spin-icon" />
              <Pause v-else-if="playingMessageId === activeTtsMessage.id" :size="15" />
              <Play v-else :size="15" />
              <span>{{
                ttsLoadingId === activeTtsMessage.id
                  ? 'Озвучка…'
                  : playingMessageId === activeTtsMessage.id
                    ? 'Пауза'
                    : 'Продолжить'
              }}</span>
            </button>
            <button
              type="button"
              class="tts-floating-close"
              title="Остановить и закрыть"
              aria-label="Остановить и закрыть"
              @click="stopTtsMessage(activeTtsMessage)"
            >
              <X :size="14" />
            </button>
          </div>
        </div>

        <div class="composer-wrap">
          <form class="composer" :class="{ 'composer--recording': isRecording }" @submit.prevent="handleSend()">
            <template v-if="isRecording">
              <div class="recording-bar">
                <span class="rec-dot" />
                <span class="rec-label">Запись… {{ formatDuration(recordingSeconds) }}</span>
              </div>
              <button
                type="button"
                class="mic-btn mic-btn--cancel"
                title="Отменить запись"
                aria-label="Отменить запись"
                @click="cancelRecording"
              >
                <X :size="16" />
              </button>
              <button
                type="button"
                class="send-btn send-btn--stop"
                title="Остановить и отправить"
                aria-label="Остановить и отправить"
                @click="stopAndSendRecording"
              >
                <ArrowUp :size="18" />
              </button>
            </template>
            <template v-else>
              <textarea
                v-model="composerText"
                rows="1"
                class="composer-input"
                placeholder="Сообщение"
                :disabled="sending || transcribingAudio"
                @keydown="handleComposerKeydown"
              />
              <button
                type="button"
                class="mic-btn"
                :disabled="sending || transcribingAudio"
                title="Записать голосовое сообщение"
                aria-label="Записать голосовое сообщение"
                @click="toggleRecording"
              >
                <Loader2 v-if="transcribingAudio" :size="16" class="spin-icon" />
                <Mic v-else :size="17" />
              </button>
              <button
                type="submit"
                class="send-btn"
                :disabled="sending || transcribingAudio || !composerText.trim()"
                aria-label="Отправить"
              >
                <Loader2 v-if="sending" :size="16" class="spin-icon" />
                <ArrowUp v-else :size="18" />
              </button>
            </template>
          </form>
        </div>
      </template>
    </section>

    <!-- CATEGORY MODAL -->
    <Teleport to="body">
      <div v-if="showCatForm" class="modal-backdrop" @click="showCatForm = false">
        <div class="modal-card" role="dialog" aria-modal="true" @click.stop>
          <div class="modal-head">
            <h3>{{ editingCatId ? 'Редактировать категорию' : 'Новая категория' }}</h3>
            <button type="button" class="icon-mini-btn" @click="showCatForm = false">
              <X :size="16" />
            </button>
          </div>
          <label class="mem-field">
            <span>Название</span>
            <input v-model="catName" type="text" placeholder="Например: Проекты, Дом, Код" />
          </label>
          <label class="mem-field">
            <span>Системный промпт категории (необязательно)</span>
            <textarea
              v-model="catPrompt"
              rows="4"
              class="mem-textarea mem-textarea--sm"
              placeholder="Дополнительные правила и стиль ответов для всех чатов этой категории…"
            />
          </label>
          <div class="mem-editor-actions">
            <button type="button" class="topbar-action-btn" @click="showCatForm = false">Отмена</button>
            <button type="button" class="btn-primary" :disabled="savingCat || !catName.trim()" @click="submitCategoryForm">
              <Save :size="14" />
              <span>Сохранить</span>
            </button>
          </div>
        </div>
      </div>

      <div v-if="showBackupsModal" class="modal-backdrop" @click="showBackupsModal = false">
        <div class="modal-card modal-card--wide" role="dialog" aria-modal="true" @click.stop>
          <div class="modal-head">
            <h3>Резервные копии: {{ selectedMemory?.slug }}</h3>
            <button type="button" class="icon-mini-btn" @click="showBackupsModal = false">
              <X :size="16" />
            </button>
          </div>
          <div v-if="backupsLoading" class="chat-center-muted">
            <Loader2 :size="16" class="spin-icon" />
            <span>Загрузка…</span>
          </div>
          <div v-else-if="backupsList.length === 0" class="sidebar-empty">
            Резервных копий пока нет.
          </div>
          <div v-else class="backups-list">
            <div v-for="b in backupsList" :key="b.id" class="backup-item">
              <div class="backup-head">
                <span class="backup-meta">
                  <strong>{{ b.source === 'drive' ? 'Google Диск' : 'Локальная БД' }}</strong>
                  · {{ formatSyncTime(b.created_at) }}
                </span>
                <button
                  type="button"
                  class="topbar-action-btn"
                  :disabled="restoringBackupId === b.id"
                  @click="restoreBackup(b)"
                >
                  <Loader2 v-if="restoringBackupId === b.id" :size="12" class="spin-icon" />
                  <RotateCcw v-else :size="12" />
                  <span>Восстановить</span>
                </button>
              </div>
              <pre class="backup-preview">{{ b.content.slice(0, 600) }}{{ b.content.length > 600 ? '…' : '' }}</pre>
            </div>
          </div>
        </div>
      </div>
    </Teleport>
  </main>
</template>

<style scoped>
.brain-page {
  flex: 1;
  min-height: 0;
  display: flex;
  position: relative;
  overflow: hidden;
  background: var(--bg-canvas);
}

.brain-sidebar {
  width: 268px;
  flex-shrink: 0;
  background: var(--bg-surface);
  border-right: 1px solid var(--border-subtle);
  display: flex;
  flex-direction: column;
  padding: 12px;
  gap: 10px;
  overflow-y: auto;
}

.sidebar-backdrop {
  display: none;
}

.sidebar-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.sidebar-brand {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-weight: 700;
  font-size: 0.96rem;
}

.accent-icon {
  color: var(--accent-primary);
}

.memory-switch-btn {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-size: 0.82rem;
  font-weight: 600;
  text-align: left;
}

.memory-switch-btn--active {
  border-color: var(--accent-primary);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
}

.sidebar-section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 0.72rem;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--text-muted);
  margin-top: 4px;
}

.categories-list,
.threads-list {
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.sidebar-empty {
  font-size: 0.78rem;
  color: var(--text-muted);
  padding: 6px 4px;
  line-height: 1.35;
}

.cat-row,
.thread-row {
  display: flex;
  align-items: center;
  gap: 2px;
  border-radius: var(--radius-sm);
  padding-right: 2px;
}

.cat-row--active,
.thread-row--active {
  background: var(--accent-primary-soft);
}

.cat-btn,
.thread-btn {
  flex: 1;
  min-width: 0;
  border: none;
  background: transparent;
  padding: 6px 8px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  text-align: left;
  font-size: 0.84rem;
  color: var(--text-primary);
}

.cat-name,
.thread-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.cat-count {
  font-size: 0.72rem;
  color: var(--text-muted);
}

.thread-rename-input {
  flex: 1;
  min-width: 0;
  padding: 5px 8px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--accent-primary);
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-size: 0.82rem;
}

.row-actions {
  display: inline-flex;
  align-items: center;
  opacity: 0.65;
}

.cat-row:hover .row-actions,
.thread-row:hover .row-actions {
  opacity: 1;
}

.icon-mini-btn {
  width: 24px;
  height: 24px;
  border-radius: var(--radius-sm);
  border: none;
  background: transparent;
  color: var(--text-secondary);
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

.icon-mini-btn:hover {
  background: var(--bg-surface-hover);
  color: var(--text-primary);
}

.icon-mini-btn--danger:hover {
  color: var(--status-danger);
}

.brain-main {
  flex: 1;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.brain-topbar {
  padding: 10px 16px;
  border-bottom: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-shrink: 0;
}

.topbar-left,
.topbar-right {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.topbar-title {
  margin: 0;
  font-size: 0.98rem;
  font-weight: 700;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.notes-toggle {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 0.78rem;
  color: var(--text-secondary);
  cursor: pointer;
  white-space: nowrap;
}

.topbar-action-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 6px 11px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-size: 0.78rem;
  font-weight: 600;
  white-space: nowrap;
}

.chat-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  padding: 18px 16px;
  display: flex;
  flex-direction: column;
}

.chat-center-muted {
  margin: auto;
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--text-muted);
  font-size: 0.88rem;
}

.chat-empty {
  margin: auto;
  max-width: 480px;
  text-align: center;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
}

.chat-empty-badge {
  width: 48px;
  height: 48px;
  border-radius: var(--radius-full);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  display: grid;
  place-items: center;
}

.chat-empty h2 {
  margin: 0;
  font-size: 1.15rem;
}

.chat-empty p {
  margin: 0;
  font-size: 0.86rem;
  line-height: 1.5;
  color: var(--text-secondary);
}

.chat-thread {
  width: 100%;
  max-width: 780px;
  margin: 0 auto;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.msg-row {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}

.msg-row--user {
  justify-content: flex-end;
}

.msg-avatar {
  width: 28px;
  height: 28px;
  border-radius: var(--radius-full);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  display: grid;
  place-items: center;
  flex-shrink: 0;
  margin-top: 2px;
}

.msg-bubble {
  min-width: 0;
  max-width: min(680px, 88%);
  padding: 11px 14px;
  border-radius: var(--radius-lg);
  font-size: 0.92rem;
  line-height: 1.55;
  overflow: hidden;
}

.msg-row--user .msg-bubble {
  background: var(--accent-primary);
  color: var(--text-on-accent);
  border-bottom-right-radius: 4px;
}

.msg-row--assistant .msg-bubble {
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  color: var(--text-primary);
  border-top-left-radius: 4px;
}

.msg-bubble--thinking {
  color: var(--text-muted);
  font-style: italic;
}

.msg-content {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
}

.msg-footer {
  margin-top: 10px;
  padding-top: 8px;
  border-top: 1px solid var(--border-subtle);
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.msg-meta-pills {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  min-width: 0;
  max-width: 100%;
}

.tts-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 9px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  color: var(--text-secondary);
  font-size: 0.74rem;
  font-weight: 600;
}

.tts-btn--playing,
.tts-btn--paused {
  border-color: var(--accent-primary);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
}

.tts-btn--stop {
  padding: 3px 8px;
}

.composer--recording {
  border-color: var(--status-danger);
}

.recording-bar {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 0;
  font-size: 0.9rem;
  color: var(--status-danger);
  font-weight: 600;
}

.rec-dot {
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: var(--status-danger);
  animation: rec-pulse 1.1s ease-in-out infinite;
}

@keyframes rec-pulse {
  0%, 100% { opacity: 1; transform: scale(1); }
  50% { opacity: 0.45; transform: scale(0.85); }
}

.mic-btn {
  width: 36px;
  height: 36px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

.mic-btn:hover:not(:disabled) {
  color: var(--accent-primary);
  border-color: var(--accent-primary);
}

.mic-btn:disabled {
  opacity: 0.55;
}

.mic-btn--cancel {
  color: var(--status-danger);
  border-color: color-mix(in srgb, var(--status-danger) 35%, transparent);
}

.send-btn--stop {
  background: var(--status-danger);
}

.meta-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 7px;
  border-radius: var(--radius-full);
  background: var(--bg-surface-muted);
  font-size: 0.68rem;
  color: var(--text-muted);
}

.meta-pill--mem {
  color: var(--accent-primary-text);
  max-width: 100%;
  min-width: 0;
  overflow: hidden;
}

.meta-pill-icon {
  flex-shrink: 0;
}

.meta-pill-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tts-floating-wrap {
  display: flex;
  justify-content: center;
  padding: 6px 16px 2px;
  background: transparent;
  flex-shrink: 0;
  pointer-events: none;
}

.tts-floating-pill {
  pointer-events: auto;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 6px 4px 4px;
  border-radius: var(--radius-full);
  border: 1px solid color-mix(in srgb, var(--accent-primary) 38%, var(--border-subtle));
  background: var(--bg-surface);
  box-shadow: 0 6px 18px rgba(0, 0, 0, 0.14);
}

.tts-floating-toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  border: none;
  border-radius: var(--radius-full);
  background: var(--accent-primary);
  color: var(--text-on-accent);
  font-size: 0.82rem;
  font-weight: 600;
}

.tts-floating-toggle:disabled {
  opacity: 0.75;
}

.tts-floating-close {
  width: 28px;
  height: 28px;
  border-radius: var(--radius-full);
  border: none;
  background: transparent;
  color: var(--text-secondary);
  display: grid;
  place-items: center;
}

.tts-floating-close:hover {
  background: var(--bg-surface-hover);
  color: var(--text-primary);
}

.used-notes {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 5px;
  color: var(--text-muted);
}

.note-link-pill {
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  color: var(--text-secondary);
  border-radius: var(--radius-full);
  padding: 2px 8px;
  font-size: 0.72rem;
}

.mem-suggestions {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.mem-sug-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 10px;
  border-radius: var(--radius-md);
  background: var(--accent-primary-soft);
  border: 1px solid color-mix(in srgb, var(--accent-primary) 30%, transparent);
}

.mem-sug-info {
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: 0.76rem;
  min-width: 0;
}

.mem-sug-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 10px;
  border: none;
  border-radius: var(--radius-full);
  background: var(--accent-primary);
  color: var(--text-on-accent);
  font-size: 0.74rem;
  font-weight: 600;
  flex-shrink: 0;
}

.mem-sug-btn:disabled {
  opacity: 0.7;
}

.composer-wrap {
  padding: 10px 16px calc(12px + var(--safe-bottom));
  border-top: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  flex-shrink: 0;
}

.composer {
  max-width: 780px;
  margin: 0 auto;
  display: flex;
  align-items: flex-end;
  gap: 8px;
  padding: 6px 6px 6px 14px;
  border-radius: 22px;
  border: 1px solid var(--border-strong);
  background: var(--bg-canvas);
}

.composer-input {
  flex: 1;
  min-width: 0;
  border: none;
  outline: none;
  resize: none;
  max-height: 140px;
  background: transparent;
  color: var(--text-primary);
  font-size: 0.92rem;
  line-height: 1.45;
  padding: 6px 0;
  font-family: inherit;
}

.send-btn {
  width: 36px;
  height: 36px;
  border-radius: var(--radius-full);
  border: none;
  background: var(--accent-primary);
  color: var(--text-on-accent);
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

.send-btn:disabled {
  background: var(--bg-surface-muted);
  color: var(--text-muted);
}

/* MEMORY PANEL */
.memory-pane {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.sync-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 14px;
  border-bottom: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  font-size: 0.78rem;
  flex-shrink: 0;
}

.sync-bar-info {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 7px;
  min-width: 0;
  color: var(--text-secondary);
}

.sync-icon {
  color: var(--accent-primary);
  flex-shrink: 0;
}

.sync-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--text-muted);
  flex-shrink: 0;
}

.sync-dot--ok {
  background: var(--status-success, #22c55e);
}

.sync-dot--error {
  background: var(--status-danger);
}

.sync-dot--running {
  background: var(--accent-primary);
}

.sync-text--muted {
  color: var(--text-muted);
}

.sync-counts {
  color: var(--text-muted);
  font-family: monospace;
  font-size: 0.74rem;
}

.sync-error {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--status-danger);
  max-width: 340px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.memory-workspace {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: 240px 1fr;
  overflow: hidden;
}

.memory-files-col {
  border-right: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  padding: 12px;
  display: flex;
  flex-direction: column;
  gap: 6px;
  overflow-y: auto;
}

.memory-files-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 0.78rem;
  font-weight: 700;
  color: var(--text-muted);
  margin-bottom: 4px;
}

.memory-file-item {
  position: relative;
  text-align: left;
  padding: 8px 10px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.memory-file-item--active {
  border-color: var(--accent-primary);
  background: var(--accent-primary-soft);
}

.mf-slug {
  font-size: 0.75rem;
  font-family: monospace;
  color: var(--accent-primary-text);
  overflow: hidden;
  text-overflow: ellipsis;
}

.mf-title {
  font-size: 0.82rem;
  color: var(--text-primary);
}

.mf-badges {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-top: 2px;
}

.mf-badge,
.mf-sync-badge {
  font-size: 0.62rem;
  font-weight: 700;
  text-transform: uppercase;
  padding: 1px 5px;
  border-radius: var(--radius-sm);
  background: var(--bg-surface-muted);
  color: var(--text-muted);
}

.mf-sync-badge--synced {
  color: var(--status-success, #16a34a);
}

.mf-sync-badge--pending_push {
  color: var(--accent-primary-text);
}

.mf-sync-badge--conflict {
  color: var(--status-danger);
  background: color-mix(in srgb, var(--status-danger) 12%, transparent);
}

.mem-conflict-banner {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-radius: var(--radius-md);
  border: 1px solid color-mix(in srgb, var(--status-danger) 35%, transparent);
  background: color-mix(in srgb, var(--status-danger) 10%, transparent);
  color: var(--status-danger);
  font-size: 0.8rem;
}

.mem-actions-left {
  display: flex;
  align-items: center;
  gap: 8px;
}

.modal-card--wide {
  width: min(640px, 100%);
  max-height: 82vh;
}

.backups-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  overflow-y: auto;
  max-height: 60vh;
}

.backup-item {
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md);
  background: var(--bg-canvas);
  padding: 10px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.backup-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.backup-meta {
  font-size: 0.78rem;
  color: var(--text-secondary);
}

.backup-preview {
  margin: 0;
  font-size: 0.75rem;
  font-family: monospace;
  white-space: pre-wrap;
  word-break: break-word;
  color: var(--text-muted);
  max-height: 150px;
  overflow-y: auto;
}

.memory-editor-col {
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  overflow-y: auto;
}

.mem-form-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 10px;
}

.mem-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 0.78rem;
  color: var(--text-secondary);
}

.mem-field input,
.mem-textarea {
  padding: 8px 10px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-primary);
  font-size: 0.86rem;
  font-family: inherit;
}

.mem-field--grow {
  flex: 1;
  min-height: 220px;
}

.mem-textarea {
  flex: 1;
  min-height: 220px;
  resize: vertical;
  font-family: monospace;
  line-height: 1.5;
}

.mem-textarea--sm {
  min-height: 96px;
  font-family: inherit;
}

.mem-editor-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.btn-primary {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 14px;
  border: none;
  border-radius: var(--radius-full);
  background: var(--accent-primary);
  color: var(--text-on-accent);
  font-size: 0.82rem;
  font-weight: 600;
}

.btn-danger-ghost {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 6px 12px;
  border-radius: var(--radius-full);
  border: 1px solid color-mix(in srgb, var(--status-danger) 40%, transparent);
  background: transparent;
  color: var(--status-danger);
  font-size: 0.8rem;
  font-weight: 600;
}

/* MODAL */
.modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 80;
  background: rgba(9, 12, 16, 0.5);
  display: grid;
  place-items: center;
  padding: 16px;
}

.modal-card {
  width: min(440px, 100%);
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-lg);
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  box-shadow: var(--shadow-md);
}

.modal-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.modal-head h3 {
  margin: 0;
  font-size: 1rem;
}

.mobile-only {
  display: none;
}

@media (max-width: 819px) {
  .mobile-only {
    display: grid;
  }

  .sidebar-backdrop {
    display: block;
    position: fixed;
    inset: 0;
    z-index: 45;
    background: rgba(9, 12, 16, 0.45);
  }

  .brain-sidebar {
    position: fixed;
    top: 0;
    bottom: 0;
    left: 0;
    z-index: 50;
    transform: translateX(-100%);
    transition: transform 0.2s ease;
    padding-top: calc(14px + var(--safe-top));
    padding-bottom: calc(14px + var(--safe-bottom));
  }

  .brain-sidebar--open {
    transform: translateX(0);
  }

  .memory-workspace {
    grid-template-columns: 1fr;
    grid-template-rows: 170px 1fr;
  }

  .memory-files-col {
    border-right: none;
    border-bottom: 1px solid var(--border-subtle);
  }
}

.spin-icon {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}
</style>
