<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { useRouter } from 'vue-router'
import {
  AlertTriangle,
  ArrowLeft,
  ArrowUp,
  BookOpen,
  Brain,
  Check,
  ChevronDown,
  ChevronRight,
  Cloud,
  Copy,
  Database,
  FileText,
  Folder,
  FolderInput,
  FolderPlus,
  History,
  Image as ImageIcon,
  Link2,
  Loader2,
  Paperclip,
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
  Search,
  Sparkles,
  SquarePen,
  Trash2,
  Volume2,
  X
} from 'lucide-vue-next'
import { useToast } from '@/composables/useToast'
import { RecorderService } from '@/services/audio/RecorderService'
import {
  brainApi,
  type AttachedLinkPayload,
  type BrainCategory,
  type BrainMemoryBackup,
  type BrainMemoryFile,
  type BrainMemorySuggestion,
  type BrainMessage,
  type BrainSpace,
  type BrainSyncStatus,
  type BrainThread,
  type DrivePickerFile
} from '@/services/brain/brainApi'
import {
  brainDb,
  normalizeCacheUrl,
  type OutboxItem
} from '@/services/brain/brainIndexedDb'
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

// Brain Spaces (3-layer personalization)
const spaces = ref<BrainSpace[]>([])
const selectedSpaceIdForNew = shallowRef<string | null>(null)

// Link resolver + IndexedDB cache
interface AttachedLinkItem extends AttachedLinkPayload {
  fromCache?: boolean
}
const attachedLinks = ref<AttachedLinkItem[]>([])
const previewingLink = ref<AttachedLinkItem | null>(null)
const showLinkModal = shallowRef(false)
const linkUrlInput = shallowRef('')
const linkResolving = shallowRef(false)
const linkNeedsManual = shallowRef(false)
const linkManualError = shallowRef('')
const linkManualTitle = shallowRef('')
const linkManualContent = shallowRef('')

// Media/file attachments
interface PendingFileAttachment {
  id: string
  file: Blob
  filename: string
  mimeType: string
  size: number
  previewUrl: string | null
}
const MAX_ATTACHMENTS_COUNT = 5
const MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024
const MAX_TOTAL_ATTACHMENTS_BYTES = 20 * 1024 * 1024
const attachedFiles = ref<PendingFileAttachment[]>([])
const fileInputRef = ref<HTMLInputElement | null>(null)

// Gemini-style "+" attachment menu & Google Drive picker
const showAttachMenu = shallowRef(false)
const attachMenuWrapRef = ref<HTMLElement | null>(null)
const showDriveModal = shallowRef(false)
const driveConfigured = shallowRef(true)
const driveLoading = shallowRef(false)
const driveError = shallowRef('')
const driveSearch = shallowRef('')
const driveFiles = ref<DrivePickerFile[]>([])
const attachingDriveFileId = shallowRef<string | null>(null)

// IndexedDB Outbox / Retry buffer
const outboxItems = ref<OutboxItem[]>([])
const retryingOutboxId = shallowRef<string | null>(null)

// Category modal/form (local context at section level)
const showCatForm = shallowRef(false)
const editingCatId = shallowRef<string | null>(null)
const catName = shallowRef('')
const catPrompt = shallowRef('')
const catPinnedDocIds = ref<string[]>([])
const catRagScopes = ref<string[]>([])
const catModelOverride = shallowRef('')
const savingCat = shallowRef(false)

// Thread settings modal/form (move between sections + local context at chat level)
const showThreadForm = shallowRef(false)
const editingThreadSettingsId = shallowRef<string | null>(null)
const threadSettingsTitle = shallowRef('')
const threadSettingsCategoryId = shallowRef('')
const threadSettingsPrompt = shallowRef('')
const threadSettingsPinnedDocIds = ref<string[]>([])
const threadSettingsRagScopes = ref<string[]>([])
const threadSettingsModelOverride = shallowRef('')
const savingThreadSettings = shallowRef(false)

// Bottom action sheet (Gemini-style long-press menu) & move-to-section sheet
type ActionSheetTarget =
  | { kind: 'category'; item: BrainCategory }
  | { kind: 'thread'; item: BrainThread }
const actionSheetTarget = ref<ActionSheetTarget | null>(null)
const showMoveThreadSheet = shallowRef(false)
const movingThreadId = shallowRef<string | null>(null)
const movingThreadSaving = shallowRef(false)
let longPressTimer: number | null = null
let longPressStartX = 0
let longPressStartY = 0
let suppressNextRowClick = false

// Separate full-height Memory & RAG picker sheet
const memoryPickerTarget = shallowRef<'category' | 'thread' | null>(null)
const memoryPickerSearch = shallowRef('')

// Expanded folders inside hierarchical memory / RAG picker
const expandedMemoryFolders = ref<Record<string, boolean>>({})

// Thread rename state
const editingThreadId = shallowRef<string | null>(null)
const editingThreadTitle = shallowRef('')

// Memory panel state (list <-> editor on mobile)
const memorySearch = shallowRef('')
const mobileMemoryView = shallowRef<'list' | 'editor'>('list')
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

// Copy feedback
const copiedMessageId = shallowRef<string | null>(null)
const copiedBlockKey = shallowRef<string | null>(null)
const markdownPreviewKeys = ref<Record<string, boolean>>({})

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

// Voice recording state
const recorder = new RecorderService()
const isRecording = shallowRef(false)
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
const filteredMemoryFiles = computed(() => {
  const q = memorySearch.value.trim().toLowerCase()
  if (!q) return memoryFiles.value
  return memoryFiles.value.filter(
    (f) =>
      (f.title || '').toLowerCase().includes(q) ||
      (f.description || '').toLowerCase().includes(q) ||
      (f.slug || '').toLowerCase().includes(q)
  )
})
const activeTtsMessage = computed(() => {
  const id = playingMessageId.value || pausedMessageId.value || ttsLoadingId.value
  if (!id) return null
  return messages.value.find((m) => m.id === id) ?? null
})

function memoryFileName(slug: string): string {
  const parts = (slug || '').split('/')
  const name = parts[parts.length - 1] || slug
  return name.replace(/\.md$/i, '')
}

function memoryFolderKey(slug: string): string {
  const parts = (slug || '').split('/').filter(Boolean)
  if (parts.length <= 1) return 'root'
  return parts[0].toLowerCase()
}

function memoryFolderLabel(slugOrKey: string): string {
  const key = slugOrKey.includes('/') ? memoryFolderKey(slugOrKey) : (slugOrKey || '').toLowerCase()
  if (!key || key === 'root') return 'Основное'
  if (key === 'work') return 'Работа'
  if (key === 'career') return 'Карьера'
  if (key === 'life') return 'Жизнь'
  if (key === 'family') return 'Семья'
  if (key === 'people') return 'Люди и семья'
  if (key === 'projects') return 'Проекты'
  if (key === 'topics') return 'Темы'
  if (key === 'profile') return 'Профиль'
  if (key === 'workflows') return 'Рабочие процессы'
  if (key === 'devices' || key === 'tools') return 'Устройства и инструменты'
  return key.charAt(0).toUpperCase() + key.slice(1).replace(/[_-]+/g, ' ')
}

function cleanMemorySnippet(text: string): string {
  const cleaned = text
    .replace(/<!--([\s\S]*?)-->/g, ' ')
    .replace(/^---[\s\S]*?---\s*/m, ' ')
    .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
    .replace(/\b(?:parent|slug|tags|updated|created|source|file|path|category|status|type|id|author|ref)\s*:\s*\S+/gi, ' ')
    .replace(/\S+\.md\b/gi, ' ')
    .replace(/^\s*#+\s.*$/gm, ' ')
    .replace(/[`*_>|#]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
  if (!cleaned) return ''
  // Filter out strings that are mostly Latin technical tokens / paths
  const hasLetters = /[а-яёА-ЯЁa-zA-Z]{3,}/.test(cleaned)
  if (!hasLetters) return ''
  return cleaned.length > 110 ? `${cleaned.slice(0, 110).trim()}…` : cleaned
}

function humanMemoryDescription(file: BrainMemoryFile): string {
  const desc = cleanMemorySnippet(file.description || '')
  if (desc) return desc
  const lines = (file.content || '')
    .replace(/<!--([\s\S]*?)-->/g, ' ')
    .replace(/^---[\s\S]*?---\s*/m, ' ')
    .split('\n')
  for (const line of lines) {
    const t = line.trim()
    if (!t || t.startsWith('#') || t.startsWith('---')) continue
    if (/^(?:parent|slug|tags|updated|created|source|file|path|category|status|type|id|author|ref)\s*:/i.test(t)) continue
    const snippet = cleanMemorySnippet(t)
    if (snippet && snippet.length >= 12) return snippet
  }
  return ''
}

interface MemoryFolderGroup {
  key: string
  scopeValue: string | null
  label: string
  docs: BrainMemoryFile[]
}

const memoryFolderGroups = computed<MemoryFolderGroup[]>(() => {
  const map = new Map<string, BrainMemoryFile[]>()
  for (const doc of memoryFiles.value) {
    if (doc.is_index) continue
    const key = memoryFolderKey(doc.slug)
    const list = map.get(key)
    if (list) list.push(doc)
    else map.set(key, [doc])
  }
  const groups: MemoryFolderGroup[] = []
  for (const [key, docs] of map.entries()) {
    docs.sort((a, b) => humanMemoryTitle(a).localeCompare(humanMemoryTitle(b), 'ru'))
    groups.push({
      key,
      scopeValue: key === 'root' ? null : key,
      label: memoryFolderLabel(key),
      docs
    })
  }
  groups.sort((a, b) => {
    if (a.key === 'root') return 1
    if (b.key === 'root') return -1
    return a.label.localeCompare(b.label, 'ru')
  })
  return groups
})

const movingThreadTarget = computed(() =>
  movingThreadId.value ? threads.value.find((t) => t.id === movingThreadId.value) ?? null : null
)

function isFolderExpanded(key: string): boolean {
  return Boolean(expandedMemoryFolders.value[key])
}

function toggleMemoryFolder(key: string) {
  expandedMemoryFolders.value = {
    ...expandedMemoryFolders.value,
    [key]: !expandedMemoryFolders.value[key]
  }
}

function initExpandedMemoryFolders(pinnedIds: string[], ragScopes: string[]) {
  const next: Record<string, boolean> = {}
  const pinnedSet = new Set(pinnedIds)
  const scopeSet = new Set(ragScopes.map((s) => s.toLowerCase()))
  for (const group of memoryFolderGroups.value) {
    const hasPinned = group.docs.some((d) => pinnedSet.has(d.id))
    const hasScope = group.scopeValue ? scopeSet.has(group.scopeValue.toLowerCase()) : false
    if (hasPinned || hasScope) next[group.key] = true
  }
  if (Object.keys(next).length === 0 && memoryFolderGroups.value.length > 0) {
    next[memoryFolderGroups.value[0].key] = true
  }
  expandedMemoryFolders.value = next
}

function toggleScopeInList(list: string[], scope: string) {
  const idx = list.indexOf(scope)
  if (idx === -1) list.push(scope)
  else list.splice(idx, 1)
}

function countPinnedInGroup(group: MemoryFolderGroup, pinnedIds: string[]): number {
  const set = new Set(pinnedIds)
  return group.docs.reduce((acc, d) => acc + (set.has(d.id) ? 1 : 0), 0)
}

function customRagScopes(scopes: string[]): string[] {
  const known = new Set(
    memoryFolderGroups.value
      .map((g) => g.scopeValue)
      .filter((v): v is string => Boolean(v))
  )
  return scopes.filter((s) => !known.has(s))
}

const activePickerPinnedIds = computed(() =>
  memoryPickerTarget.value === 'category'
    ? catPinnedDocIds.value
    : memoryPickerTarget.value === 'thread'
      ? threadSettingsPinnedDocIds.value
      : []
)

const activePickerRagScopes = computed(() =>
  memoryPickerTarget.value === 'category'
    ? catRagScopes.value
    : memoryPickerTarget.value === 'thread'
      ? threadSettingsRagScopes.value
      : []
)

const filteredMemoryFolderGroups = computed<MemoryFolderGroup[]>(() => {
  const q = memoryPickerSearch.value.trim().toLowerCase()
  if (!q) return memoryFolderGroups.value
  const result: MemoryFolderGroup[] = []
  for (const group of memoryFolderGroups.value) {
    const groupMatch = group.label.toLowerCase().includes(q)
    const docs = groupMatch
      ? group.docs
      : group.docs.filter(
          (doc) =>
            humanMemoryTitle(doc).toLowerCase().includes(q) ||
            humanMemoryDescription(doc).toLowerCase().includes(q)
        )
    if (groupMatch || docs.length > 0) {
      result.push({ ...group, docs })
    }
  }
  return result
})

function isGroupExpandedInPicker(key: string): boolean {
  if (memoryPickerSearch.value.trim()) return true
  return isFolderExpanded(key)
}

function openMemoryPicker(target: 'category' | 'thread') {
  memoryPickerSearch.value = ''
  const pinned = target === 'category' ? catPinnedDocIds.value : threadSettingsPinnedDocIds.value
  const scopes = target === 'category' ? catRagScopes.value : threadSettingsRagScopes.value
  initExpandedMemoryFolders(pinned, scopes)
  memoryPickerTarget.value = target
}

function closeMemoryPicker() {
  memoryPickerTarget.value = null
  memoryPickerSearch.value = ''
}

function toggleActivePickerDoc(docId: string) {
  const target = memoryPickerTarget.value
  if (!target) return
  const list = target === 'category' ? catPinnedDocIds.value : threadSettingsPinnedDocIds.value
  const idx = list.indexOf(docId)
  if (idx === -1) list.push(docId)
  else list.splice(idx, 1)
}

function toggleActivePickerScope(scope: string) {
  const target = memoryPickerTarget.value
  if (!target) return
  const list = target === 'category' ? catRagScopes.value : threadSettingsRagScopes.value
  toggleScopeInList(list, scope)
}

function clearActiveMemoryPicker() {
  const target = memoryPickerTarget.value
  if (!target) return
  if (target === 'category') {
    catPinnedDocIds.value = []
    catRagScopes.value = []
  } else {
    threadSettingsPinnedDocIds.value = []
    threadSettingsRagScopes.value = []
  }
}

function memorySummaryText(pinnedIds: string[], scopes: string[]): string {
  const parts: string[] = []
  if (scopes.length > 0) {
    parts.push(`${scopes.length} ${scopes.length === 1 ? 'область' : scopes.length < 5 ? 'области' : 'областей'}`)
  }
  if (pinnedIds.length > 0) {
    parts.push(`${pinnedIds.length} ${pinnedIds.length === 1 ? 'файл' : pinnedIds.length < 5 ? 'файла' : 'файлов'}`)
  }
  return parts.length > 0 ? parts.join(' · ') : 'Не выбрано'
}

function humanMemoryTitle(file: BrainMemoryFile): string {
  if (file.is_index) return 'Главная карта знаний'
  const t = (file.title || '').trim()
  if (t && t !== file.slug && !t.includes('/')) return t
  return memoryFileName(file.slug).replace(/_/g, ' ')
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

function stopStreaming() {
  if (streamTimer !== null) {
    window.clearTimeout(streamTimer)
    streamTimer = null
  }
  streamingMessageId.value = null
  streamingText.value = ''
}

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

function formatInlineMarkdown(text: string): string {
  const codeTokens: string[] = []
  let out = text.replace(/`([^`\n]+)`/g, (_m, code: string) => {
    const idx = codeTokens.push(`<code class="md-code">${code}</code>`) - 1
    return `\u0000CODE${idx}\u0000`
  })
  out = out.replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>')
  out = out.replace(/(^|[\s(«"])\*([^*\n]+)\*(?=[\s.,;:!?)»"]|$)/g, '$1<em>$2</em>')
  out = out.replace(/\u0000CODE(\d+)\u0000/g, (_m, i: string) => codeTokens[Number(i)] || '')
  return out
}

function renderMarkdown(raw: string): string {
  if (!raw) return ''
  const escaped = escapeHtml(raw.replace(/\r\n/g, '\n'))
  const blocks: string[] = []
  const codeBlockTokens: string[] = []
  const withoutFences = escaped.replace(/```[a-zA-Z0-9_-]*\n?([\s\S]*?)```/g, (_m, code: string) => {
    const idx = codeBlockTokens.push(`<pre class="md-pre"><code>${code.trimEnd()}</code></pre>`) - 1
    return `\n\u0000BLOCK${idx}\u0000\n`
  })
  const lines = withoutFences.split('\n')
  let i = 0
  while (i < lines.length) {
    const line = lines[i].trimEnd()
    const trimmed = line.trim()
    if (!trimmed) {
      i += 1
      continue
    }
    const blockMatch = trimmed.match(/^\u0000BLOCK(\d+)\u0000$/)
    if (blockMatch) {
      blocks.push(codeBlockTokens[Number(blockMatch[1])] || '')
      i += 1
      continue
    }
    if (/^([-*_])\1{2,}$/.test(trimmed)) {
      blocks.push('<hr class="md-hr" />')
      i += 1
      continue
    }
    const headingMatch = trimmed.match(/^(#{1,6})\s+(.+)$/)
    if (headingMatch) {
      const level = Math.min(3, headingMatch[1].length)
      blocks.push(`<h${level + 1} class="md-h md-h--${level}">${formatInlineMarkdown(headingMatch[2])}</h${level + 1}>`)
      i += 1
      continue
    }
    if (/^&gt;\s?/.test(trimmed)) {
      const quoteLines: string[] = []
      while (i < lines.length && /^&gt;\s?/.test(lines[i].trim())) {
        quoteLines.push(formatInlineMarkdown(lines[i].trim().replace(/^&gt;\s?/, '')))
        i += 1
      }
      blocks.push(`<blockquote class="md-quote">${quoteLines.join('<br />')}</blockquote>`)
      continue
    }
    if (/^[-*•]\s+/.test(trimmed)) {
      const items: string[] = []
      while (i < lines.length && /^[-*•]\s+/.test(lines[i].trim())) {
        items.push(`<li>${formatInlineMarkdown(lines[i].trim().replace(/^[-*•]\s+/, ''))}</li>`)
        i += 1
      }
      blocks.push(`<ul class="md-list">${items.join('')}</ul>`)
      continue
    }
    if (/^\d+\.\s+/.test(trimmed)) {
      const items: string[] = []
      while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
        items.push(`<li>${formatInlineMarkdown(lines[i].trim().replace(/^\d+\.\s+/, ''))}</li>`)
        i += 1
      }
      blocks.push(`<ol class="md-list md-list--ol">${items.join('')}</ol>`)
      continue
    }
    const paraLines: string[] = []
    while (
      i < lines.length &&
      lines[i].trim() !== '' &&
      !/^\u0000BLOCK(\d+)\u0000$/.test(lines[i].trim()) &&
      !/^(#{1,6})\s+/.test(lines[i].trim()) &&
      !/^&gt;\s?/.test(lines[i].trim()) &&
      !/^([-*_])\1{2,}$/.test(lines[i].trim()) &&
      !/^[-*•]\s+/.test(lines[i].trim()) &&
      !/^\d+\.\s+/.test(lines[i].trim())
    ) {
      paraLines.push(formatInlineMarkdown(lines[i].trim()))
      i += 1
    }
    if (paraLines.length > 0) {
      blocks.push(`<p class="md-p">${paraLines.join('<br />')}</p>`)
    }
  }
  return blocks.join('')
}


type MessageSegment =
  | { type: 'markdown'; html: string; key: string }
  | { type: 'code'; lang: string; code: string; key: string }

function parseMessageSegments(msg: BrainMessage): MessageSegment[] {
  const raw = getDisplayedContent(msg).replace(/\r\n/g, '\n')
  if (!raw) return []
  const segments: MessageSegment[] = []
  const fenceRe = /```([a-zA-Z0-9_-]*)\n?([\s\S]*?)(?:```|$)/g
  let lastIndex = 0
  let match: RegExpExecArray | null
  let idx = 0
  while ((match = fenceRe.exec(raw)) !== null) {
    if (match.index > lastIndex) {
      const before = raw.slice(lastIndex, match.index).trim()
      if (before) {
        segments.push({ type: 'markdown', html: renderMarkdown(before), key: `${msg.id}:md:${idx++}` })
      }
    }
    const lang = (match[1] || '').trim().toLowerCase()
    const code = (match[2] || '').replace(/\n$/, '')
    if (code.trim() || lang) {
      segments.push({ type: 'code', lang, code, key: `${msg.id}:code:${idx++}` })
    }
    lastIndex = fenceRe.lastIndex
    if (!match[0].endsWith('```')) break
  }
  if (lastIndex < raw.length) {
    const rest = raw.slice(lastIndex).trim()
    if (rest) {
      segments.push({ type: 'markdown', html: renderMarkdown(rest), key: `${msg.id}:md:${idx++}` })
    }
  }
  return segments
}

function isMarkdownFence(lang: string): boolean {
  return lang === 'markdown' || lang === 'md'
}

function codeBlockLabel(lang: string): string {
  if (lang === 'markdown' || lang === 'md') return 'Markdown'
  if (lang === 'text' || lang === 'txt' || lang === 'plain') return 'Текст'
  if (!lang) return 'Текст'
  return lang.toUpperCase()
}

function toggleCodePreview(key: string) {
  markdownPreviewKeys.value = {
    ...markdownPreviewKeys.value,
    [key]: !markdownPreviewKeys.value[key]
  }
}

async function copyCodeBlock(key: string, code: string) {
  try {
    await navigator.clipboard.writeText(code)
    copiedBlockKey.value = key
    toast.success('Скопировано')
    window.setTimeout(() => {
      if (copiedBlockKey.value === key) copiedBlockKey.value = null
    }, 1800)
  } catch {
    toast.error('Не удалось скопировать текст')
  }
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

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} Б`
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} КБ`
  return `${(bytes / (1024 * 1024)).toFixed(1)} МБ`
}

function formatLinkCharCount(len: number): string {
  if (!len) return '0'
  if (len < 1000) return `${len}`
  return `${(len / 1000).toFixed(1)}k`
}

function linkSourceLabel(item: AttachedLinkItem): string {
  const base = item.fromCache
    ? 'Кэш'
    : item.source === 'hh_api'
      ? 'HH API'
      : item.source === 'external_reader'
        ? 'Reader'
        : item.source === 'client_manual'
          ? 'Вручную'
          : 'Web'
  const len = (item.markdown || '').length
  return len > 0 ? `${base} · ${formatLinkCharCount(len)}` : base
}

function clearAttachedFiles() {
  for (const af of attachedFiles.value) {
    if (af.previewUrl) URL.revokeObjectURL(af.previewUrl)
  }
  attachedFiles.value = []
}

function removeAttachedFile(id: string) {
  const target = attachedFiles.value.find((f) => f.id === id)
  if (target?.previewUrl) URL.revokeObjectURL(target.previewUrl)
  attachedFiles.value = attachedFiles.value.filter((f) => f.id !== id)
}

function toggleAttachMenu() {
  if (sending.value) return
  showAttachMenu.value = !showAttachMenu.value
}

function closeAttachMenu() {
  showAttachMenu.value = false
}

function handleDocumentClick(event: MouseEvent) {
  if (!showAttachMenu.value) return
  const target = event.target as Node | null
  if (attachMenuWrapRef.value && target && !attachMenuWrapRef.value.contains(target)) {
    showAttachMenu.value = false
  }
}

function triggerFilePicker() {
  closeAttachMenu()
  fileInputRef.value?.click()
}

function openLinkFromMenu() {
  closeAttachMenu()
  openLinkModal()
}

async function fetchDriveFiles() {
  driveLoading.value = true
  driveError.value = ''
  try {
    const res = await brainApi.listDriveFiles(driveSearch.value.trim(), 30)
    driveConfigured.value = res.configured
    driveFiles.value = res.files
  } catch (err) {
    driveError.value = humanizeError(err, 'Не удалось загрузить список файлов с Google Диска.')
  } finally {
    driveLoading.value = false
  }
}

function openDrivePickerModal() {
  closeAttachMenu()
  showDriveModal.value = true
  driveError.value = ''
  void fetchDriveFiles()
}

async function attachDriveFile(item: DrivePickerFile) {
  if (attachingDriveFileId.value) return
  if (attachedFiles.value.length >= MAX_ATTACHMENTS_COUNT) {
    toast.error(`Можно прикрепить не более ${MAX_ATTACHMENTS_COUNT} файлов.`)
    return
  }
  attachingDriveFileId.value = item.id
  try {
    const dl = await brainApi.downloadDriveFile(item.id, item.name, item.mime_type)
    const totalBytes = attachedFiles.value.reduce((s, f) => s + f.size, 0)
    if (dl.size > MAX_ATTACHMENT_BYTES) {
      toast.error(`Файл «${dl.filename}» превышает лимит 10 МБ.`)
      return
    }
    if (totalBytes + dl.size > MAX_TOTAL_ATTACHMENTS_BYTES) {
      toast.error('Суммарный размер вложений превышает 20 МБ.')
      return
    }
    const previewUrl = dl.mimeType.startsWith('image/') ? URL.createObjectURL(dl.blob) : null
    attachedFiles.value.push({
      id: `drive-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      file: dl.blob,
      filename: dl.filename,
      mimeType: dl.mimeType,
      size: dl.size,
      previewUrl
    })
    showDriveModal.value = false
    toast.success(`Добавлено с Диска: ${dl.filename}`)
  } catch (err) {
    toast.error(humanizeError(err, 'Не удалось прикрепить файл с Google Диска.'))
  } finally {
    attachingDriveFileId.value = null
  }
}

function driveFileIconLabel(kind: string): string {
  if (kind === 'image') return 'Фото'
  if (kind === 'audio') return 'Аудио'
  if (kind === 'pdf') return 'PDF'
  if (kind === 'gdoc') return 'Google Doc'
  return 'Файл'
}

function handleFilesSelected(event: Event) {
  const input = event.target as HTMLInputElement
  const picked = Array.from(input.files || [])
  input.value = ''
  if (picked.length === 0) return

  let totalBytes = attachedFiles.value.reduce((s, f) => s + f.size, 0)
  for (const f of picked) {
    if (attachedFiles.value.length >= MAX_ATTACHMENTS_COUNT) {
      toast.error(`Можно прикрепить не более ${MAX_ATTACHMENTS_COUNT} файлов.`)
      break
    }
    if (f.size > MAX_ATTACHMENT_BYTES) {
      toast.error(`Файл «${f.name}» превышает лимит 10 МБ.`)
      continue
    }
    if (totalBytes + f.size > MAX_TOTAL_ATTACHMENTS_BYTES) {
      toast.error('Суммарный размер вложений превышает 20 МБ.')
      break
    }
    const mime = (f.type || '').toLowerCase()
    const ext = f.name.includes('.') ? f.name.split('.').pop()?.toLowerCase() || '' : ''
    const isAllowed =
      mime.startsWith('image/') ||
      mime.startsWith('audio/') ||
      mime.startsWith('text/') ||
      mime === 'application/pdf' ||
      ['txt', 'md', 'csv', 'json', 'log'].includes(ext)
    if (!isAllowed) {
      toast.error(`Неподдерживаемый тип файла: ${f.name}`)
      continue
    }
    totalBytes += f.size
    const previewUrl = mime.startsWith('image/') ? URL.createObjectURL(f) : null
    attachedFiles.value.push({
      id: `att-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      file: f,
      filename: f.name,
      mimeType: mime || 'text/plain',
      size: f.size,
      previewUrl
    })
  }
}

function openLinkModal(prefillUrl = '') {
  linkUrlInput.value = prefillUrl
  linkNeedsManual.value = false
  linkManualError.value = ''
  linkManualTitle.value = ''
  linkManualContent.value = ''
  showLinkModal.value = true
}

function removeAttachedLink(url: string) {
  const norm = normalizeCacheUrl(url)
  attachedLinks.value = attachedLinks.value.filter((l) => normalizeCacheUrl(l.url) !== norm)
}

async function resolveAndAttachLink(rawUrl: string, forceRefresh = false) {
  const normalized = normalizeCacheUrl(rawUrl)
  if (!normalized) {
    toast.error('Введите корректную ссылку.')
    return
  }
  const cacheThreadId = activeThreadId.value || '__draft__'
  linkResolving.value = true
  linkNeedsManual.value = false
  linkManualError.value = ''
  try {
    if (!forceRefresh) {
      const cached = await brainDb.getCachedLink(cacheThreadId, normalized).catch(() => null)
      if (cached) {
        const entry: AttachedLinkItem = {
          url: cached.url,
          title: cached.title,
          markdown: cached.markdown,
          source: cached.source,
          fromCache: true
        }
        attachedLinks.value = [
          ...attachedLinks.value.filter((l) => normalizeCacheUrl(l.url) !== normalized),
          entry
        ]
        showLinkModal.value = false
        toast.info('Ссылка загружена из локального кэша')
        return
      }
    }

    const res = await brainApi.resolveLink({ url: normalized })
    if (res.status === 'ok' && res.markdown.trim()) {
      await brainDb.putCachedLink({
        thread_id: cacheThreadId,
        url: res.url,
        title: res.title,
        markdown: res.markdown,
        source: res.source,
        char_count: res.char_count,
        fetched_at: res.fetched_at
      }).catch(() => undefined)
      attachedLinks.value = [
        ...attachedLinks.value.filter((l) => normalizeCacheUrl(l.url) !== normalizeCacheUrl(res.url)),
        {
          url: res.url,
          title: res.title,
          markdown: res.markdown,
          source: res.source,
          fromCache: false
        }
      ]
      showLinkModal.value = false
      toast.success(`Добавлено: ${res.title}`)
      return
    }
    linkNeedsManual.value = true
    linkManualError.value =
      res.error || 'Не удалось прочитать страницу автоматически. Вставьте текст вручную.'
    linkManualTitle.value = res.title || ''
  } catch (err) {
    linkNeedsManual.value = true
    linkManualError.value = humanizeError(
      err,
      'Не удалось распарсить ссылку. Вставьте текст страницы вручную.'
    )
  } finally {
    linkResolving.value = false
  }
}

async function submitManualLinkContent() {
  const rawUrl = linkUrlInput.value.trim()
  const content = linkManualContent.value.trim()
  if (!rawUrl || !content) {
    toast.error('Укажите ссылку и вставьте текст страницы.')
    return
  }
  const cacheThreadId = activeThreadId.value || '__draft__'
  linkResolving.value = true
  try {
    const res = await brainApi.resolveLink({
      url: rawUrl,
      client_content: content,
      client_title: linkManualTitle.value.trim() || null
    })
    await brainDb.putCachedLink({
      thread_id: cacheThreadId,
      url: res.url,
      title: res.title,
      markdown: res.markdown,
      source: res.source,
      char_count: res.char_count,
      fetched_at: res.fetched_at
    }).catch(() => undefined)
    attachedLinks.value = [
      ...attachedLinks.value.filter((l) => normalizeCacheUrl(l.url) !== normalizeCacheUrl(res.url)),
      {
        url: res.url,
        title: res.title,
        markdown: res.markdown,
        source: res.source,
        fromCache: false
      }
    ]
    showLinkModal.value = false
    toast.success('Текст страницы сохранён локально')
  } catch (err) {
    toast.error(humanizeError(err, 'Не удалось обработать вставленный текст.'))
  } finally {
    linkResolving.value = false
  }
}

async function clearCurrentThreadLinkCache() {
  if (!activeThreadId.value) return
  await brainDb.deleteLinkCacheByThread(activeThreadId.value).catch(() => undefined)
  attachedLinks.value = []
  toast.info('Кэш ссылок чата очищен')
}

async function refreshOutboxForActiveThread() {
  if (!activeThreadId.value) {
    outboxItems.value = []
    return
  }
  outboxItems.value = await brainDb.getOutboxForThread(activeThreadId.value).catch(() => [])
}

async function retryOutboxItem(item: OutboxItem) {
  if (sending.value || retryingOutboxId.value) return
  retryingOutboxId.value = item.id
  try {
    await executeSendWithOutbox({
      threadId: item.thread_id,
      text: item.text,
      links: item.links.map((l) => ({ ...l })),
      files: item.attachments.map((a) => ({
        blob: a.blob,
        filename: a.filename,
        mimeType: a.mime_type,
        size: a.size
      })),
      useNotesCtx: item.use_notes_context,
      inputMode: 'text',
      existingOutboxId: item.id
    })
  } finally {
    retryingOutboxId.value = null
  }
}

function editOutboxItem(item: OutboxItem) {
  composerText.value = item.text
  attachedLinks.value = item.links.map((l) => ({ ...l, fromCache: true }))
  clearAttachedFiles()
  for (const a of item.attachments) {
    const previewUrl = a.mime_type.startsWith('image/') ? URL.createObjectURL(a.blob) : null
    attachedFiles.value.push({
      id: `att-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      file: a.blob,
      filename: a.filename,
      mimeType: a.mime_type,
      size: a.size,
      previewUrl
    })
  }
  void brainDb.deleteOutboxItem(item.id).then(() => refreshOutboxForActiveThread())
}

async function removeOutboxItem(id: string) {
  await brainDb.deleteOutboxItem(id).catch(() => undefined)
  outboxItems.value = outboxItems.value.filter((i) => i.id !== id)
}

onBeforeUnmount(() => {
  clearLongPressTimer()
  document.removeEventListener('click', handleDocumentClick)
  stopStreaming()
  clearTtsCache()
  clearRecordingTimer()
  clearAttachedFiles()
  if (isRecording.value) {
    void recorder.cancel()
    isRecording.value = false
  }
})

async function scrollToBottom() {
  await nextTick()
  const el = scrollContainer.value
  if (el) {
    el.scrollTop = el.scrollHeight
  }
}

async function copyMessage(msg: BrainMessage) {
  try {
    await navigator.clipboard.writeText(msg.content)
    copiedMessageId.value = msg.id
    window.setTimeout(() => {
      if (copiedMessageId.value === msg.id) copiedMessageId.value = null
    }, 1500)
  } catch {
    toast.error('Не удалось скопировать текст.')
  }
}

async function loadInitial() {
  loadingInitial.value = true
  try {
    void brainDb.pruneExpiredLinks().catch(() => undefined)
    void brainDb.pruneOutbox().catch(() => undefined)
    const [cats, allThreads, mems, spList] = await Promise.all([
      brainApi.listCategories(),
      brainApi.listThreads(),
      brainApi.listMemory(),
      brainApi.listSpaces().catch(async () => {
        const cached = await brainDb.getSpacesCache().catch(() => [])
        return cached.map((c) => ({
          ...c,
          created_at: new Date(c.cached_at).toISOString(),
          updated_at: new Date(c.cached_at).toISOString()
        })) as BrainSpace[]
      })
    ])
    categories.value = cats
    threads.value = allThreads
    memoryFiles.value = mems
    spaces.value = spList
    if (spList.length > 0) {
      void brainDb.saveSpacesCache(spList).catch(() => undefined)
    }
    if (!selectedMemoryId.value && mems.length > 0) {
      const first = mems[0]
      selectedMemoryId.value = first.id
      memSlug.value = first.slug
      memTitle.value = first.title
      memDescription.value = first.description
      memContent.value = first.content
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
  document.addEventListener('click', handleDocumentClick)
  void loadInitial()
})

function openNewCategoryForm() {
  editingCatId.value = null
  catName.value = ''
  catPrompt.value = ''
  catPinnedDocIds.value = []
  catRagScopes.value = []
  catModelOverride.value = ''
  initExpandedMemoryFolders([], [])
  showCatForm.value = true
}

function openEditCategoryForm(cat: BrainCategory) {
  editingCatId.value = cat.id
  catName.value = cat.name
  catPrompt.value = cat.system_prompt || ''
  catPinnedDocIds.value = [...(cat.pinned_doc_ids || [])]
  catRagScopes.value = [...(cat.rag_scopes || [])]
  catModelOverride.value = cat.model_override || ''
  initExpandedMemoryFolders(catPinnedDocIds.value, catRagScopes.value)
  showCatForm.value = true
}

async function submitCategoryForm() {
  const name = catName.value.trim()
  if (!name || savingCat.value) return
  savingCat.value = true
  const contextPatch = {
    system_prompt: catPrompt.value.trim(),
    pinned_doc_ids: [...catPinnedDocIds.value],
    rag_scopes: [...catRagScopes.value],
    model_override: catModelOverride.value.trim() || null
  }
  try {
    if (editingCatId.value) {
      const updated = await brainApi.updateCategory(editingCatId.value, {
        name,
        ...contextPatch
      })
      const idx = categories.value.findIndex((c) => c.id === updated.id)
      if (idx !== -1) categories.value[idx] = updated
      toast.success('Раздел обновлён')
    } else {
      const created = await brainApi.createCategory(name, contextPatch.system_prompt, contextPatch)
      categories.value.push(created)
      activeCategoryId.value = created.id
      activeThreadId.value = null
      messages.value = []
      toast.success('Раздел создан')
    }
    showCatForm.value = false
  } catch (err) {
    toast.error(humanizeError(err, 'Не удалось сохранить раздел.'))
  } finally {
    savingCat.value = false
  }
}

function openThreadSettingsForm(t: BrainThread) {
  editingThreadSettingsId.value = t.id
  threadSettingsTitle.value = t.title
  threadSettingsCategoryId.value = t.category_id
  threadSettingsPrompt.value = t.system_prompt || ''
  threadSettingsPinnedDocIds.value = [...(t.pinned_doc_ids || [])]
  threadSettingsRagScopes.value = [...(t.rag_scopes || [])]
  threadSettingsModelOverride.value = t.model_override || ''
  initExpandedMemoryFolders(threadSettingsPinnedDocIds.value, threadSettingsRagScopes.value)
  showThreadForm.value = true
}

function clearLongPressTimer() {
  if (longPressTimer !== null) {
    window.clearTimeout(longPressTimer)
    longPressTimer = null
  }
}

function onRowPointerDown(target: ActionSheetTarget, ev: PointerEvent) {
  if (ev.pointerType === 'mouse' && ev.button !== 0) return
  clearLongPressTimer()
  suppressNextRowClick = false
  longPressStartX = ev.clientX
  longPressStartY = ev.clientY
  longPressTimer = window.setTimeout(() => {
    longPressTimer = null
    suppressNextRowClick = true
    try {
      navigator.vibrate?.(12)
    } catch {
      // ignore vibration errors
    }
    actionSheetTarget.value = target
  }, 420)
}

function onRowPointerMove(ev: PointerEvent) {
  if (longPressTimer === null) return
  if (Math.hypot(ev.clientX - longPressStartX, ev.clientY - longPressStartY) > 10) {
    clearLongPressTimer()
  }
}

function onRowPointerUp() {
  clearLongPressTimer()
}

function onRowContextMenu(target: ActionSheetTarget) {
  clearLongPressTimer()
  actionSheetTarget.value = target
}

function handleCategoryRowClick(catId: string) {
  if (suppressNextRowClick) {
    suppressNextRowClick = false
    return
  }
  selectCategory(catId)
}

function handleThreadRowClick(threadId: string) {
  if (suppressNextRowClick) {
    suppressNextRowClick = false
    return
  }
  openThread(threadId)
}

function closeActionSheet() {
  actionSheetTarget.value = null
}

function triggerActionEdit() {
  const target = actionSheetTarget.value
  actionSheetTarget.value = null
  if (!target) return
  if (target.kind === 'category') openEditCategoryForm(target.item)
  else openThreadSettingsForm(target.item)
}

function triggerActionMoveThread() {
  const target = actionSheetTarget.value
  actionSheetTarget.value = null
  if (!target || target.kind !== 'thread') return
  movingThreadId.value = target.item.id
  showMoveThreadSheet.value = true
}

function triggerActionDelete() {
  const target = actionSheetTarget.value
  actionSheetTarget.value = null
  if (!target) return
  if (target.kind === 'category') void removeCategory(target.item)
  else void removeThread(target.item)
}

async function moveThreadToCategory(categoryId: string) {
  const id = movingThreadId.value
  if (!id || movingThreadSaving.value) return
  const current = threads.value.find((item) => item.id === id)
  if (!current) {
    showMoveThreadSheet.value = false
    return
  }
  if (current.category_id === categoryId) {
    showMoveThreadSheet.value = false
    return
  }
  movingThreadSaving.value = true
  const prevCatId = current.category_id
  try {
    const updated = await brainApi.updateThread(id, { category_id: categoryId })
    const idx = threads.value.findIndex((item) => item.id === updated.id)
    if (idx !== -1) threads.value[idx] = updated
    const oldCat = categories.value.find((c) => c.id === prevCatId)
    if (oldCat && oldCat.thread_count > 0) oldCat.thread_count -= 1
    const newCat = categories.value.find((c) => c.id === categoryId)
    if (newCat) newCat.thread_count += 1
    if (activeThreadId.value === id) {
      activeCategoryId.value = categoryId
    }
    showMoveThreadSheet.value = false
    toast.success(newCat ? `Перенесено в «${newCat.name}»` : 'Чат перенесён')
  } catch (err) {
    toast.error(humanizeError(err, 'Не удалось перенести чат.'))
  } finally {
    movingThreadSaving.value = false
  }
}

async function submitThreadSettingsForm() {
  const id = editingThreadSettingsId.value
  const title = threadSettingsTitle.value.trim()
  if (!id || !title || savingThreadSettings.value) return
  savingThreadSettings.value = true
  const prevThread = threads.value.find((item) => item.id === id)
  const prevCatId = prevThread?.category_id
  const nextCatId = threadSettingsCategoryId.value || prevCatId
  try {
    const updated = await brainApi.updateThread(id, {
      title,
      category_id: nextCatId,
      system_prompt: threadSettingsPrompt.value.trim(),
      pinned_doc_ids: [...threadSettingsPinnedDocIds.value],
      rag_scopes: [...threadSettingsRagScopes.value],
      model_override: threadSettingsModelOverride.value.trim() || null
    })
    const idx = threads.value.findIndex((item) => item.id === updated.id)
    if (idx !== -1) threads.value[idx] = updated
    if (prevCatId && nextCatId && prevCatId !== nextCatId) {
      const oldCat = categories.value.find((c) => c.id === prevCatId)
      if (oldCat && oldCat.thread_count > 0) oldCat.thread_count -= 1
      const newCat = categories.value.find((c) => c.id === nextCatId)
      if (newCat) newCat.thread_count += 1
      if (activeThreadId.value === id) {
        activeCategoryId.value = nextCatId
      }
    }
    showThreadForm.value = false
    toast.success('Настройки чата сохранены')
  } catch (err) {
    toast.error(humanizeError(err, 'Не удалось сохранить настройки чата.'))
  } finally {
    savingThreadSettings.value = false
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

async function createNewThread(spaceId?: string | null) {
  if (!activeCategoryId.value) {
    openNewCategoryForm()
    return
  }
  const targetSpaceId = spaceId !== undefined ? spaceId : selectedSpaceIdForNew.value
  try {
    const created = await brainApi.createThread(
      activeCategoryId.value,
      'Новый чат',
      targetSpaceId
    )
    threads.value.unshift(created)
    activeThreadId.value = created.id
    activePanel.value = 'chat'
    messages.value = []
    outboxItems.value = []
    attachedLinks.value = []
    clearAttachedFiles()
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
    await refreshOutboxForActiveThread()
    await scrollToBottom()
  } catch (err) {
    toast.error(humanizeError(err, 'Не удалось загрузить историю чата.'))
  } finally {
    loadingMessages.value = false
  }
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
    await brainDb.deleteLinkCacheByThread(t.id).catch(() => undefined)
    await brainDb.deleteOutboxByThread(t.id).catch(() => undefined)
    threads.value = threads.value.filter((item) => item.id !== t.id)
    if (activeThreadId.value === t.id) {
      activeThreadId.value = null
      messages.value = []
      outboxItems.value = []
      attachedLinks.value = []
      clearAttachedFiles()
      stopStreaming()
      clearTtsCache()
    }
    toast.success('Чат удалён')
  } catch (err) {
    toast.error(humanizeError(err, 'Не удалось удалить чат.'))
  }
}

async function executeSendWithOutbox(params: {
  threadId: string
  text: string
  links: AttachedLinkPayload[]
  files: Array<{ blob: Blob; filename: string; mimeType: string; size: number }>
  useNotesCtx: boolean
  inputMode: 'text' | 'audio'
  existingOutboxId?: string
}) {
  const { threadId, text, links, files, useNotesCtx, inputMode, existingOutboxId } = params
  const tempUserId = `temp-user-${Date.now()}`
  const optimisticMsg: BrainMessage = {
    id: tempUserId,
    thread_id: threadId,
    role: 'user',
    content: text,
    meta: {
      input_mode: inputMode,
      attached_links: links.map((l) => ({ url: l.url, title: l.title, source: l.source })),
      attachments: files.map((f) => ({ filename: f.filename, mime_type: f.mimeType, size: f.size }))
    },
    created_at: new Date().toISOString()
  }

  let outboxRecordId = existingOutboxId || ''
  try {
    const saved = await brainDb.saveOutboxItem({
      id: existingOutboxId,
      thread_id: threadId,
      text,
      links: links.map((l) => ({ url: l.url, title: l.title, markdown: l.markdown, source: l.source })),
      attachments: files.map((f) => ({
        filename: f.filename,
        mime_type: f.mimeType,
        size: f.size,
        blob: f.blob
      })),
      use_notes_context: useNotesCtx,
      status: 'pending',
      error_message: null
    })
    outboxRecordId = saved.id
  } catch {
    // non-fatal if IndexedDB quota is unavailable
  }

  messages.value.push(optimisticMsg)
  await scrollToBottom()
  sending.value = true
  try {
    const res =
      files.length > 0
        ? await brainApi.sendMessageWithFiles(
            threadId,
            text,
            files.map((f) => ({ blob: f.blob, filename: f.filename })),
            useNotesCtx,
            links
          )
        : await brainApi.sendMessage(threadId, text, useNotesCtx, inputMode, links)

    if (outboxRecordId) {
      await brainDb.markOutboxSentAndClean(outboxRecordId).catch(() => undefined)
      outboxItems.value = outboxItems.value.filter((i) => i.id !== outboxRecordId)
    }

    const tempIdx = messages.value.findIndex((m) => m.id === tempUserId)
    if (tempIdx !== -1) {
      messages.value.splice(tempIdx, 1, res.user_message)
    } else {
      messages.value.push(res.user_message)
    }
    messages.value.push(res.assistant_message)
    const idx = threads.value.findIndex((t) => t.id === threadId)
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
    const errText = humanizeError(err, 'Не удалось получить ответ AI.')
    if (outboxRecordId) {
      const failed = await brainDb.markOutboxFailed(outboxRecordId, errText).catch(() => null)
      if (failed) {
        const idx = outboxItems.value.findIndex((i) => i.id === failed.id)
        if (idx !== -1) outboxItems.value[idx] = failed
        else outboxItems.value.push(failed)
      }
    }
    toast.error(errText)
  } finally {
    sending.value = false
  }
}

const canSendComposer = computed(
  () =>
    composerText.value.trim().length > 0 ||
    attachedLinks.value.length > 0 ||
    attachedFiles.value.length > 0
)

async function handleSend(overrideText?: string, inputMode: 'text' | 'audio' = 'text') {
  let text = (overrideText ?? composerText.value).trim()
  if (!text && overrideText === undefined) {
    if (attachedLinks.value.length === 1 && attachedFiles.value.length === 0) {
      text = 'Изучи прикреплённую ссылку.'
    } else if (attachedLinks.value.length > 1 && attachedFiles.value.length === 0) {
      text = 'Изучи прикреплённые ссылки.'
    } else if (attachedFiles.value.length > 0 || attachedLinks.value.length > 0) {
      text = 'Изучи прикреплённые материалы.'
    }
  }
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
      const created = await brainApi.createThread(
        activeCategoryId.value,
        'Новый чат',
        selectedSpaceIdForNew.value
      )
      threads.value.unshift(created)
      activeThreadId.value = created.id
    } catch (err) {
      toast.error(humanizeError(err, 'Не удалось создать чат.'))
      return
    }
  }

  const targetThreadId = activeThreadId.value
  const linksSnapshot: AttachedLinkPayload[] = attachedLinks.value.map((l) => ({
    url: l.url,
    title: l.title,
    markdown: l.markdown,
    source: l.source
  }))
  const filesSnapshot = attachedFiles.value.map((f) => ({
    blob: f.file,
    filename: f.filename,
    mimeType: f.mimeType,
    size: f.size
  }))

  if (overrideText === undefined) {
    composerText.value = ''
  }
  attachedLinks.value = []
  clearAttachedFiles()

  await executeSendWithOutbox({
    threadId: targetThreadId,
    text,
    links: linksSnapshot,
    files: filesSnapshot,
    useNotesCtx: useNotesContext.value,
    inputMode
  })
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
    toast.success(`Сохранено в память: ${memoryFileName(sug.slug)}`)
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
  if (sending.value) return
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
      if (fresh) {
        memSlug.value = fresh.slug
        memTitle.value = fresh.title
        memDescription.value = fresh.description
        memContent.value = fresh.content
      }
    }
    if (res.last_status === 'ok') {
      const s = res.last_summary || {}
      toast.success(`Обновлено: ↓ ${s.pulled ?? 0} · ↑ ${s.pushed ?? 0}`)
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
    toast.error(humanizeError(err, 'Не удалось загрузить историю версий.'))
  } finally {
    backupsLoading.value = false
  }
}

async function restoreBackup(backup: BrainMemoryBackup) {
  const file = selectedMemory.value
  if (!file || restoringBackupId.value) return
  if (!window.confirm('Восстановить эту версию? Текущая сохранится в истории.')) return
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
  if (!iso) return 'ещё не было'
  const dt = new Date(iso)
  if (Number.isNaN(dt.getTime())) return iso
  return dt.toLocaleString('ru-RU', {
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit'
  })
}

function openMemoryPanel() {
  activePanel.value = 'memory'
  mobileMemoryView.value = 'list'
  sidebarOpen.value = false
  void loadSyncStatus()
  if (memoryFiles.value.length === 0) {
    void brainApi.listMemory().then((list) => {
      memoryFiles.value = list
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
  mobileMemoryView.value = 'editor'
}

function startNewMemoryFile() {
  isCreatingMemory.value = true
  selectedMemoryId.value = null
  memSlug.value = 'topics/'
  memTitle.value = ''
  memDescription.value = ''
  memContent.value = ''
  mobileMemoryView.value = 'editor'
}

async function saveMemoryEditor() {
  if (savingMemory.value) return
  if (!memTitle.value.trim()) {
    toast.error('Введите заголовок.')
    return
  }
  const normalizedSlug = memSlug.value.trim() || `topics/${memTitle.value.trim().toLowerCase().replace(/\s+/g, '_')}.md`
  savingMemory.value = true
  try {
    if (isCreatingMemory.value || !selectedMemoryId.value) {
      const saved = await brainApi.upsertMemory({
        slug: normalizedSlug,
        title: memTitle.value.trim(),
        description: memDescription.value.trim(),
        content: memContent.value,
        append: false
      })
      memoryFiles.value = await brainApi.listMemory()
      const fresh = memoryFiles.value.find((m) => m.id === saved.id) ?? saved
      selectMemoryFile(fresh)
      toast.success('Сохранено')
    } else {
      await brainApi.updateMemory(selectedMemoryId.value, {
        slug: selectedMemory.value?.is_index ? undefined : normalizedSlug,
        title: memTitle.value.trim(),
        description: memDescription.value.trim(),
        content: memContent.value
      })
      memoryFiles.value = await brainApi.listMemory()
      const fresh = memoryFiles.value.find((m) => m.id === selectedMemoryId.value)
      if (fresh) {
        memSlug.value = fresh.slug
        memTitle.value = fresh.title
        memDescription.value = fresh.description
        memContent.value = fresh.content
      }
      toast.success('Сохранено')
    }
  } catch (err) {
    toast.error(humanizeError(err, 'Не удалось сохранить.'))
  } finally {
    savingMemory.value = false
  }
}

async function removeSelectedMemory() {
  const file = selectedMemory.value
  if (!file || file.is_index) return
  if (!window.confirm(`Удалить «${humanMemoryTitle(file)}»?`)) return
  try {
    await brainApi.deleteMemory(file.id)
    memoryFiles.value = await brainApi.listMemory()
    mobileMemoryView.value = 'list'
    if (memoryFiles.value.length > 0) {
      selectedMemoryId.value = memoryFiles.value[0].id
    }
    toast.success('Удалено')
  } catch (err) {
    toast.error(humanizeError(err, 'Не удалось удалить.'))
  }
}

function openAppNote(noteId: string) {
  void router.push({ name: 'note-detail', params: { id: noteId } })
}
</script>

<template>
  <main class="brain-page">
    <div v-if="sidebarOpen" class="sidebar-backdrop" @click="sidebarOpen = false" />

    <!-- GEMINI-STYLE DRAWER -->
    <aside class="brain-sidebar" :class="{ 'brain-sidebar--open': sidebarOpen }">
      <div class="sidebar-head">
        <div class="sidebar-brand">
          <Brain :size="22" class="accent-icon" />
          <span>Second Brain</span>
        </div>
        <button
          type="button"
          class="icon-tap-btn mobile-only"
          aria-label="Закрыть меню"
          @click="sidebarOpen = false"
        >
          <X :size="22" />
        </button>
      </div>

      <button
        type="button"
        class="memory-switch-btn"
        :class="{ 'memory-switch-btn--active': activePanel === 'memory' }"
        @click="openMemoryPanel"
      >
        <Database :size="20" />
        <span class="memory-switch-label">Память</span>
        <span class="memory-switch-count">{{ memoryFiles.length }}</span>
      </button>

      <div class="sidebar-section-head">
        <span>Разделы</span>
        <button
          type="button"
          class="icon-tap-btn"
          title="Новый раздел"
          aria-label="Новый раздел"
          @click="openNewCategoryForm"
        >
          <FolderPlus :size="19" />
        </button>
      </div>

      <div class="categories-list">
        <div v-if="categories.length === 0" class="sidebar-empty">
          Создайте первый раздел, например «Работа» или «Проекты».
        </div>
        <div
          v-for="cat in categories"
          :key="cat.id"
          class="cat-row"
          :class="{ 'cat-row--active': activeCategoryId === cat.id && activePanel === 'chat' }"
          @pointerdown="onRowPointerDown({ kind: 'category', item: cat }, $event)"
          @pointermove="onRowPointerMove"
          @pointerup="onRowPointerUp"
          @pointercancel="onRowPointerUp"
          @pointerleave="onRowPointerUp"
          @contextmenu.prevent="onRowContextMenu({ kind: 'category', item: cat })"
        >
          <button type="button" class="cat-btn" @click="handleCategoryRowClick(cat.id)">
            <span class="cat-name">{{ cat.name }}</span>
            <span class="cat-count">{{ cat.thread_count }}</span>
          </button>
        </div>
      </div>

      <div class="sidebar-section-head">
        <span>Чаты</span>
        <button
          type="button"
          class="icon-tap-btn"
          title="Новый чат"
          aria-label="Новый чат"
          @click="createNewThread()"
        >
          <MessageSquarePlus :size="19" />
        </button>
      </div>

      <div class="threads-list">
        <div v-if="filteredThreads.length === 0" class="sidebar-empty">
          Пока нет чатов в этом разделе.
        </div>
        <div
          v-for="t in filteredThreads"
          :key="t.id"
          class="thread-row"
          :class="{ 'thread-row--active': activeThreadId === t.id && activePanel === 'chat' }"
          @pointerdown="onRowPointerDown({ kind: 'thread', item: t }, $event)"
          @pointermove="onRowPointerMove"
          @pointerup="onRowPointerUp"
          @pointercancel="onRowPointerUp"
          @pointerleave="onRowPointerUp"
          @contextmenu.prevent="onRowContextMenu({ kind: 'thread', item: t })"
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
            <button type="button" class="thread-btn" @click="handleThreadRowClick(t.id)">
              <span class="thread-title">{{ t.title }}</span>
            </button>
          </template>
        </div>
      </div>

      <div class="sidebar-footer">
        <button type="button" class="sidebar-new-chat-btn" @click="createNewThread()">
          <SquarePen :size="19" />
          <span>Новый чат</span>
        </button>
      </div>
    </aside>

    <!-- MAIN CONTENT -->
    <section class="brain-main">
      <header class="brain-topbar">
        <div class="topbar-left">
          <button
            v-if="activePanel === 'memory' && mobileMemoryView === 'editor'"
            type="button"
            class="icon-tap-btn mobile-only"
            aria-label="Назад к списку"
            @click="mobileMemoryView = 'list'"
          >
            <ArrowLeft :size="22" />
          </button>
          <button
            v-else
            type="button"
            class="icon-tap-btn mobile-only"
            aria-label="Открыть меню"
            @click="sidebarOpen = true"
          >
            <Menu :size="22" />
          </button>
          <h1 class="topbar-title">
            {{
              activePanel === 'memory'
                ? mobileMemoryView === 'editor' && !isCreatingMemory && selectedMemory
                  ? humanMemoryTitle(selectedMemory)
                  : isCreatingMemory && mobileMemoryView === 'editor'
                    ? 'Новая запись'
                    : 'Память'
                : activeThread?.title || activeCategory?.name || 'Second Brain'
            }}
          </h1>

        </div>

        <div class="topbar-right">
          <template v-if="activePanel === 'chat'">
            <button
              type="button"
              class="icon-tap-btn"
              :class="{ 'icon-tap-btn--active': useNotesContext }"
              :title="useNotesContext ? 'Заметки подключены' : 'Заметки отключены'"
              aria-label="Использовать заметки"
              @click="useNotesContext = !useNotesContext"
            >
              <BookOpen :size="20" />
            </button>
            <button
              type="button"
              class="icon-tap-btn"
              title="Новый чат"
              aria-label="Новый чат"
              @click="createNewThread()"
            >
              <SquarePen :size="21" />
            </button>
          </template>
          <button
            v-else
            type="button"
            class="topbar-pill-btn"
            @click="activePanel = 'chat'"
          >
            <Sparkles :size="16" />
            <span>К чату</span>
          </button>
        </div>
      </header>

      <!-- FLOATING CIRCULAR TTS CONTROL (GEMINI STYLE: TOP-RIGHT) -->
      <div
        v-if="activePanel === 'chat' && activeTtsMessage"
        class="tts-float-corner"
      >
        <button
          type="button"
          class="tts-float-circle"
          :disabled="ttsLoadingId === activeTtsMessage.id"
          :aria-label="playingMessageId === activeTtsMessage.id ? 'Пауза' : 'Продолжить озвучку'"
          :title="playingMessageId === activeTtsMessage.id ? 'Пауза' : 'Продолжить'"
          @click="toggleTts(activeTtsMessage)"
        >
          <Loader2 v-if="ttsLoadingId === activeTtsMessage.id" :size="20" class="spin-icon" />
          <Pause v-else-if="playingMessageId === activeTtsMessage.id" :size="20" />
          <Play v-else :size="20" />
        </button>
        <button
          v-if="playingMessageId === activeTtsMessage.id || pausedMessageId === activeTtsMessage.id"
          type="button"
          class="tts-float-reset"
          aria-label="Остановить и сбросить"
          title="Остановить"
          @click="stopTtsMessage(activeTtsMessage)"
        >
          <X :size="14" />
        </button>
      </div>

      <!-- MEMORY PANEL (HUMAN-FRIENDLY 2-STEP UX) -->
      <div
        v-if="activePanel === 'memory'"
        class="memory-pane"
        :class="`memory-pane--${mobileMemoryView}`"
      >
        <div class="memory-workspace">
          <!-- LIST COLUMN -->
          <div class="memory-files-col">
            <div class="memory-sync-card">
              <div class="sync-info-line">
                <Cloud :size="16" class="sync-icon" />
                <template v-if="syncStatus && !syncStatus.configured">
                  <span>Google Диск не подключён</span>
                </template>
                <template v-else-if="syncStatus">
                  <span class="sync-dot" :class="`sync-dot--${syncStatus.last_status}`" />
                  <span>Обновлено {{ formatSyncTime(syncStatus.last_sync_at) }}</span>
                </template>
                <span v-else>Проверка…</span>
              </div>
              <button
                type="button"
                class="icon-tap-btn"
                title="Синхронизировать с Google Диском"
                aria-label="Синхронизировать"
                :disabled="syncingNow || (syncStatus !== null && !syncStatus.configured)"
                @click="runManualSync"
              >
                <RefreshCw :size="18" :class="{ 'spin-icon': syncingNow }" />
              </button>
            </div>

            <div class="memory-search-row">
              <div class="memory-search-box">
                <Search :size="17" class="search-icon" />
                <input
                  v-model="memorySearch"
                  type="text"
                  placeholder="Поиск в памяти"
                />
              </div>
              <button
                type="button"
                class="btn-primary btn-primary--round"
                title="Новая запись"
                aria-label="Новая запись"
                @click="startNewMemoryFile"
              >
                <Plus :size="20" />
              </button>
            </div>

            <div class="memory-list-scroll">
              <div v-if="filteredMemoryFiles.length === 0" class="sidebar-empty">
                Ничего не найдено.
              </div>
              <button
                v-for="file in filteredMemoryFiles"
                :key="file.id"
                type="button"
                class="memory-file-item"
                :class="{ 'memory-file-item--active': !isCreatingMemory && selectedMemoryId === file.id }"
                @click="selectMemoryFile(file)"
              >
                <div class="mf-top">
                  <span class="mf-title">{{ humanMemoryTitle(file) }}</span>
                  <span class="mf-folder">{{ file.is_index ? 'Индекс' : memoryFolderLabel(file.slug) }}</span>
                </div>
                <span v-if="file.description" class="mf-desc">{{ file.description }}</span>
                <div v-if="file.sync_status === 'conflict' || file.sync_status === 'pending_push'" class="mf-status-row">
                  <span v-if="file.sync_status === 'conflict'" class="mf-warn">
                    <AlertTriangle :size="12" /> Конфликт версий
                  </span>
                  <span v-else class="mf-pending">Ожидает отправки</span>
                </div>
              </button>
            </div>
          </div>

          <!-- EDITOR COLUMN -->
          <div class="memory-editor-col">
            <div v-if="selectedMemory?.sync_error" class="mem-conflict-banner">
              <AlertTriangle :size="16" />
              <span>{{ selectedMemory.sync_error }}</span>
            </div>

            <label class="mem-field">
              <span>Заголовок</span>
              <input v-model="memTitle" type="text" placeholder="О чём эта запись" />
            </label>

            <label class="mem-field">
              <span>Кратко</span>
              <input
                v-model="memDescription"
                type="text"
                placeholder="Одно предложение — чтобы ИИ знал, когда сюда заглянуть"
              />
            </label>

            <label class="mem-field mem-field--grow">
              <span>Текст</span>
              <textarea
                v-model="memContent"
                class="mem-textarea"
                placeholder="Запишите факты, договорённости, планы или правила…"
              />
            </label>

            <details class="mem-advanced">
              <summary>Папка и имя файла</summary>
              <label class="mem-field mem-field--nested">
                <input
                  v-model="memSlug"
                  type="text"
                  :disabled="!isCreatingMemory && Boolean(selectedMemory?.is_index)"
                  placeholder="topics/my_topic.md"
                />
              </label>
            </details>

            <div class="mem-editor-actions">
              <div class="mem-actions-left">
                <button
                  v-if="!isCreatingMemory && selectedMemory && !selectedMemory.is_index"
                  type="button"
                  class="btn-ghost-danger"
                  @click="removeSelectedMemory"
                >
                  <Trash2 :size="17" />
                  <span>Удалить</span>
                </button>
                <button
                  v-if="!isCreatingMemory && selectedMemory && ((selectedMemory.backup_count ?? 0) > 0 || selectedMemory.sync_status === 'conflict')"
                  type="button"
                  class="topbar-pill-btn"
                  @click="openBackupsModal(selectedMemory)"
                >
                  <History :size="16" />
                  <span>История ({{ selectedMemory.backup_count ?? 0 }})</span>
                </button>
              </div>
              <button
                type="button"
                class="btn-primary"
                :disabled="savingMemory"
                @click="saveMemoryEditor"
              >
                <Loader2 v-if="savingMemory" :size="17" class="spin-icon" />
                <Save v-else :size="17" />
                <span>Сохранить</span>
              </button>
            </div>
          </div>
        </div>
      </div>

      <!-- CHAT PANEL (GEMINI STYLE) -->
      <template v-else>
        <div ref="scrollContainer" class="chat-scroll">
          <div v-if="loadingInitial || loadingMessages" class="chat-center-muted">
            <Loader2 :size="22" class="spin-icon" />
            <span>Загрузка…</span>
          </div>

          <div v-else-if="messages.length === 0" class="chat-empty">
            <div class="chat-empty-badge">
              <Sparkles :size="28" />
            </div>
            <h2>Чем помочь?</h2>
            <p>
              Напишите или продиктуйте вопрос — голосовой ответ включится сам.
            </p>
          </div>

          <div v-else class="chat-thread">
            <div
              v-for="msg in messages"
              :key="msg.id"
              class="msg-row"
              :class="`msg-row--${msg.role}`"
            >
              <div class="msg-bubble">
                <div v-if="msg.role === 'assistant'" class="msg-assistant-body">
                  <template v-for="seg in parseMessageSegments(msg)" :key="seg.key">
                    <div
                      v-if="seg.type === 'markdown'"
                      class="msg-markdown"
                      v-html="seg.html"
                    />
                    <div v-else class="md-card">
                      <div class="md-card-head">
                        <span class="md-card-lang">{{ codeBlockLabel(seg.lang) }}</span>
                        <div class="md-card-actions">
                          <button
                            v-if="isMarkdownFence(seg.lang)"
                            type="button"
                            class="md-card-btn"
                            @click="toggleCodePreview(seg.key)"
                          >
                            <span>{{ markdownPreviewKeys[seg.key] ? 'Исходник' : 'Просмотр' }}</span>
                          </button>
                          <button
                            type="button"
                            class="md-card-btn"
                            :class="{ 'md-card-btn--done': copiedBlockKey === seg.key }"
                            @click="copyCodeBlock(seg.key, seg.code)"
                          >
                            <Check v-if="copiedBlockKey === seg.key" :size="14" />
                            <Copy v-else :size="14" />
                            <span>{{ copiedBlockKey === seg.key ? 'Скопировано' : 'Копировать' }}</span>
                          </button>
                        </div>
                      </div>
                      <div
                        v-if="isMarkdownFence(seg.lang) && markdownPreviewKeys[seg.key]"
                        class="md-card-rendered msg-markdown"
                        v-html="renderMarkdown(seg.code)"
                      />
                      <pre v-else class="md-card-pre"><code>{{ seg.code }}</code></pre>
                    </div>
                  </template>
                </div>
                <div v-else class="msg-user-body">
                  <p class="msg-content">{{ msg.content }}</p>
                  <div v-if="msg.meta?.attached_links?.length" class="msg-sent-links">
                    <span
                      v-for="(lnk, lIdx) in msg.meta.attached_links"
                      :key="`${lnk.url}-${lIdx}`"
                      class="msg-sent-link-chip"
                      :title="lnk.url"
                    >
                      <Link2 :size="12" />
                      <span class="msg-sent-link-title">{{ lnk.title || lnk.url }}</span>
                    </span>
                  </div>
                </div>

                <div v-if="msg.role === 'assistant'" class="msg-footer">
                  <div class="msg-actions-row">
                    <button
                      type="button"
                      class="msg-icon-btn"
                      :title="copiedMessageId === msg.id ? 'Скопировано' : 'Копировать'"
                      aria-label="Копировать"
                      @click="copyMessage(msg)"
                    >
                      <Check v-if="copiedMessageId === msg.id" :size="19" />
                      <Copy v-else :size="19" />
                    </button>

                    <span
                      v-if="msg.meta?.model"
                      class="model-chip"
                      :title="`Модель: ${msg.meta.model}`"
                    >
                      {{ msg.meta.model }}
                    </span>

                    <button
                      type="button"
                      class="msg-icon-btn msg-icon-btn--right"
                      :class="{
                        'msg-icon-btn--active': playingMessageId === msg.id || pausedMessageId === msg.id
                      }"
                      :disabled="ttsLoadingId === msg.id"
                      :title="
                        playingMessageId === msg.id
                          ? 'Пауза'
                          : pausedMessageId === msg.id
                            ? 'Продолжить'
                            : 'Озвучить'
                      "
                      aria-label="Озвучить ответ"
                      @click="toggleTts(msg)"
                    >
                      <Loader2 v-if="ttsLoadingId === msg.id" :size="20" class="spin-icon" />
                      <Pause v-else-if="playingMessageId === msg.id" :size="20" />
                      <Play v-else-if="pausedMessageId === msg.id" :size="20" />
                      <Volume2 v-else :size="21" />
                    </button>
                  </div>

                  <div
                    v-if="(msg.meta?.used_memory_slugs && msg.meta.used_memory_slugs.length > 0) || (msg.meta?.used_notes && msg.meta.used_notes.length > 0)"
                    class="msg-meta-pills"
                  >
                    <span
                      v-for="slug in msg.meta?.used_memory_slugs || []"
                      :key="`${msg.id}-${slug}`"
                      class="meta-pill meta-pill--mem"
                      :title="slug"
                    >
                      <Database :size="12" class="meta-pill-icon" />
                      <span class="meta-pill-text">{{ memoryFileName(slug) }}</span>
                    </span>
                    <button
                      v-for="note in msg.meta?.used_notes || []"
                      :key="note.id"
                      type="button"
                      class="note-link-pill"
                      @click="openAppNote(note.id)"
                    >
                      <BookOpen :size="12" class="meta-pill-icon" />
                      <span class="meta-pill-text">{{ note.title }}</span>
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
                        <strong>Сохранить в память: {{ memoryFileName(sug.slug) }}</strong>
                        <span>{{ sug.content_append }}</span>
                      </div>
                      <button
                        type="button"
                        class="mem-sug-btn"
                        :disabled="savedSuggestionKeys.has(suggestionKey(msg.id, sIdx))"
                        @click="applyMemorySuggestion(msg.id, sIdx, sug)"
                      >
                        <Check v-if="savedSuggestionKeys.has(suggestionKey(msg.id, sIdx))" :size="15" />
                        <Save v-else :size="15" />
                        <span>{{ savedSuggestionKeys.has(suggestionKey(msg.id, sIdx)) ? 'Сохранено' : 'Сохранить' }}</span>
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            </div>

            <div
              v-for="item in outboxItems"
              :key="item.id"
              class="outbox-card"
            >
              <div class="outbox-head">
                <AlertTriangle :size="15" class="outbox-warn-icon" />
                <span>{{ item.status === 'failed' ? 'Не отправлено' : 'Ожидает отправки' }}</span>
                <span v-if="item.links.length > 0" class="outbox-meta-chip">
                  <Link2 :size="11" /> {{ item.links.length }}
                </span>
                <span v-if="item.attachments.length > 0" class="outbox-meta-chip">
                  <Paperclip :size="11" /> {{ item.attachments.length }}
                </span>
              </div>
              <p class="outbox-text">{{ item.text }}</p>
              <p v-if="item.error_message" class="outbox-error">{{ item.error_message }}</p>
              <div class="outbox-actions">
                <button
                  type="button"
                  class="outbox-btn outbox-btn--primary"
                  :disabled="sending || retryingOutboxId === item.id"
                  @click="retryOutboxItem(item)"
                >
                  <Loader2 v-if="retryingOutboxId === item.id" :size="14" class="spin-icon" />
                  <RotateCcw v-else :size="14" />
                  <span>Повторить</span>
                </button>
                <button type="button" class="outbox-btn" @click="editOutboxItem(item)">
                  <Pencil :size="14" />
                  <span>Изменить</span>
                </button>
                <button type="button" class="outbox-btn outbox-btn--danger" @click="removeOutboxItem(item.id)">
                  <Trash2 :size="14" />
                </button>
              </div>
            </div>

            <div v-if="sending" class="msg-row msg-row--assistant">
              <div class="msg-bubble msg-bubble--thinking">
                <Loader2 :size="18" class="spin-icon" />
                <span>Думаю…</span>
              </div>
            </div>
          </div>
        </div>

        <div class="composer-wrap">
          <div
            v-if="attachedLinks.length > 0 || attachedFiles.length > 0"
            class="composer-attachments"
          >
            <div
              v-for="lnk in attachedLinks"
              :key="lnk.url"
              class="attach-chip attach-chip--link"
            >
              <Link2 :size="13" class="attach-chip-icon" />
              <button
                type="button"
                class="attach-chip-preview-btn"
                :title="`Предпросмотр: ${lnk.url}`"
                @click="previewingLink = lnk"
              >
                <span class="attach-chip-text">{{ lnk.title }}</span>
                <span class="attach-chip-badge">{{ linkSourceLabel(lnk) }}</span>
              </button>
              <button
                type="button"
                class="attach-chip-action"
                title="Обновить (без кэша)"
                @click="resolveAndAttachLink(lnk.url, true)"
              >
                <RefreshCw :size="12" />
              </button>
              <button
                type="button"
                class="attach-chip-action"
                title="Убрать"
                @click="removeAttachedLink(lnk.url)"
              >
                <X :size="13" />
              </button>
            </div>

            <div
              v-for="af in attachedFiles"
              :key="af.id"
              class="attach-chip"
            >
              <img
                v-if="af.previewUrl"
                :src="af.previewUrl"
                :alt="af.filename"
                class="attach-thumb"
              />
              <ImageIcon v-else-if="af.mimeType.startsWith('image/')" :size="13" class="attach-chip-icon" />
              <FileText v-else :size="13" class="attach-chip-icon" />
              <span class="attach-chip-text">{{ af.filename }}</span>
              <span class="attach-chip-badge">{{ formatFileSize(af.size) }}</span>
              <button
                type="button"
                class="attach-chip-action"
                title="Убрать"
                @click="removeAttachedFile(af.id)"
              >
                <X :size="13" />
              </button>
            </div>
          </div>

          <input
            ref="fileInputRef"
            type="file"
            multiple
            accept="image/*,audio/*,application/pdf,.txt,.md,.csv,.json"
            style="display: none"
            @change="handleFilesSelected"
          />

          <form class="composer" :class="{ 'composer--recording': isRecording }" @submit.prevent="handleSend()">
            <template v-if="isRecording">
              <div class="recording-bar">
                <span class="rec-dot" />
                <span class="rec-label">Запись · {{ formatDuration(recordingSeconds) }}</span>
              </div>
              <button
                type="button"
                class="composer-icon-btn composer-icon-btn--danger"
                title="Отменить"
                aria-label="Отменить запись"
                @click="cancelRecording"
              >
                <X :size="20" />
              </button>
              <button
                type="button"
                class="send-btn send-btn--stop"
                title="Отправить"
                aria-label="Остановить и отправить"
                @click="stopAndSendRecording"
              >
                <ArrowUp :size="21" />
              </button>
            </template>
            <template v-else>
              <div ref="attachMenuWrapRef" class="attach-menu-wrap">
                <div v-if="showAttachMenu" class="attach-menu" role="menu">
                  <button
                    type="button"
                    class="attach-menu-item"
                    role="menuitem"
                    @click="triggerFilePicker"
                  >
                    <span class="attach-menu-icon"><Paperclip :size="18" /></span>
                    <span class="attach-menu-copy">
                      <strong>Файлы и медиа</strong>
                      <small>Фото, аудио, PDF, текст</small>
                    </span>
                  </button>
                  <button
                    type="button"
                    class="attach-menu-item"
                    role="menuitem"
                    @click="openDrivePickerModal"
                  >
                    <span class="attach-menu-icon attach-menu-icon--drive"><Cloud :size="18" /></span>
                    <span class="attach-menu-copy">
                      <strong>Google Диск</strong>
                      <small>Документы и файлы с Диска</small>
                    </span>
                  </button>
                  <button
                    type="button"
                    class="attach-menu-item"
                    role="menuitem"
                    @click="openLinkFromMenu"
                  >
                    <span class="attach-menu-icon"><Link2 :size="18" /></span>
                    <span class="attach-menu-copy">
                      <strong>Добавить ссылку</strong>
                      <small>HH, статьи или текст вручную</small>
                    </span>
                  </button>
                </div>
                <button
                  type="button"
                  class="composer-icon-btn composer-plus-btn"
                  :class="{ 'composer-plus-btn--open': showAttachMenu }"
                  :disabled="sending"
                  title="Добавить вложение"
                  aria-label="Добавить вложение"
                  :aria-expanded="showAttachMenu"
                  @click.stop="toggleAttachMenu"
                >
                  <Plus :size="22" />
                </button>
              </div>
              <textarea
                v-model="composerText"
                rows="1"
                class="composer-input"
                placeholder="Сообщение"
                :disabled="sending"
                @keydown="handleComposerKeydown"
              />
              <button
                type="button"
                class="composer-icon-btn"
                :disabled="sending"
                title="Голосовое сообщение"
                aria-label="Записать голосовое сообщение"
                @click="toggleRecording"
              >
                <Mic :size="21" />
              </button>
              <button
                v-if="canSendComposer || sending"
                type="submit"
                class="send-btn"
                :disabled="sending || !canSendComposer"
                aria-label="Отправить"
              >
                <Loader2 v-if="sending" :size="20" class="spin-icon" />
                <ArrowUp v-else :size="21" />
              </button>
            </template>
          </form>
        </div>
      </template>
    </section>

    <!-- MODALS -->
    <Teleport to="body">
      <div v-if="showDriveModal" class="modal-backdrop" @click="showDriveModal = false">
        <div class="modal-card modal-card--wide" role="dialog" aria-modal="true" @click.stop>
          <div class="modal-head">
            <h3 class="drive-modal-title">
              <Cloud :size="19" class="accent-icon" />
              <span>Google Диск</span>
            </h3>
            <button type="button" class="icon-tap-btn" @click="showDriveModal = false">
              <X :size="20" />
            </button>
          </div>

          <div v-if="!driveConfigured" class="drive-empty-state">
            <Cloud :size="28" class="sync-icon" />
            <p>Google Диск не подключён на сервере. Добавьте учётные данные Drive в `.env`, чтобы выбирать файлы прямо из чата.</p>
          </div>

          <template v-else>
            <div class="memory-search-row">
              <div class="memory-search-box">
                <Search :size="17" class="search-icon" />
                <input
                  v-model="driveSearch"
                  type="text"
                  placeholder="Поиск по названию файла"
                  @keydown.enter.prevent="fetchDriveFiles"
                />
              </div>
              <button
                type="button"
                class="icon-tap-btn"
                title="Обновить список"
                aria-label="Обновить список"
                :disabled="driveLoading"
                @click="fetchDriveFiles"
              >
                <RefreshCw :size="18" :class="{ 'spin-icon': driveLoading }" />
              </button>
            </div>

            <div v-if="driveError" class="mem-conflict-banner">
              <AlertTriangle :size="16" />
              <span>{{ driveError }}</span>
            </div>

            <div v-if="driveLoading" class="chat-center-muted drive-list-loading">
              <Loader2 :size="18" class="spin-icon" />
              <span>Загрузка файлов…</span>
            </div>

            <div v-else-if="driveFiles.length === 0" class="sidebar-empty">
              Подходящих файлов не найдено.
            </div>

            <div v-else class="drive-files-list">
              <button
                v-for="item in driveFiles"
                :key="item.id"
                type="button"
                class="drive-file-row"
                :disabled="attachingDriveFileId !== null"
                @click="attachDriveFile(item)"
              >
                <span class="drive-file-icon">
                  <Loader2 v-if="attachingDriveFileId === item.id" :size="18" class="spin-icon" />
                  <ImageIcon v-else-if="item.icon_kind === 'image'" :size="18" />
                  <Volume2 v-else-if="item.icon_kind === 'audio'" :size="18" />
                  <FileText v-else :size="18" />
                </span>
                <span class="drive-file-info">
                  <span class="drive-file-name">{{ item.name }}</span>
                  <span class="drive-file-meta">
                    {{ driveFileIconLabel(item.icon_kind) }}
                    <template v-if="item.size !== null"> · {{ formatFileSize(item.size) }}</template>
                    <template v-if="item.modified_time"> · {{ formatSyncTime(item.modified_time) }}</template>
                  </span>
                </span>
                <Plus :size="18" class="drive-file-add" />
              </button>
            </div>
          </template>
        </div>
      </div>

      <div v-if="showLinkModal" class="modal-backdrop" @click="showLinkModal = false">
        <div class="modal-card" role="dialog" aria-modal="true" @click.stop>
          <div class="modal-head">
            <h3>{{ linkNeedsManual ? 'Вставить текст страницы' : 'Добавить ссылку' }}</h3>
            <button type="button" class="icon-tap-btn" @click="showLinkModal = false">
              <X :size="20" />
            </button>
          </div>
          <label class="mem-field">
            <span>URL страницы (HH, статьи, и др.)</span>
            <input
              v-model="linkUrlInput"
              type="url"
              placeholder="https://hh.ru/vacancy/..."
              @keydown.enter.prevent="!linkNeedsManual && resolveAndAttachLink(linkUrlInput)"
            />
          </label>
          <template v-if="linkNeedsManual">
            <div class="mem-conflict-banner">
              <AlertTriangle :size="16" />
              <span>{{ linkManualError }}</span>
            </div>
            <label class="mem-field">
              <span>Заголовок (необязательно)</span>
              <input v-model="linkManualTitle" type="text" placeholder="Например: Объявление на Циан" />
            </label>
            <label class="mem-field">
              <span>Текст или HTML страницы</span>
              <textarea
                v-model="linkManualContent"
                rows="5"
                class="mem-textarea mem-textarea--sm"
                placeholder="Вставьте скопированный текст со страницы…"
              />
            </label>
          </template>
          <div class="mem-editor-actions">
            <button
              v-if="activeThreadId"
              type="button"
              class="btn-ghost-danger"
              @click="clearCurrentThreadLinkCache"
            >
              <span>Сбросить кэш</span>
            </button>
            <div class="mem-actions-left">
              <button type="button" class="topbar-pill-btn" @click="showLinkModal = false">Отмена</button>
              <button
                v-if="linkNeedsManual"
                type="button"
                class="btn-primary"
                :disabled="linkResolving || !linkManualContent.trim()"
                @click="submitManualLinkContent"
              >
                <Loader2 v-if="linkResolving" :size="16" class="spin-icon" />
                <span>Сохранить</span>
              </button>
              <button
                v-else
                type="button"
                class="btn-primary"
                :disabled="linkResolving || !linkUrlInput.trim()"
                @click="resolveAndAttachLink(linkUrlInput)"
              >
                <Loader2 v-if="linkResolving" :size="16" class="spin-icon" />
                <span>Загрузить</span>
              </button>
            </div>
          </div>
        </div>
      </div>

      <!-- GEMINI-STYLE LONG-PRESS ACTION SHEET -->
      <div v-if="actionSheetTarget" class="modal-backdrop" @click="closeActionSheet">
        <div class="modal-card modal-card--sheet" role="dialog" aria-modal="true" @click.stop>
          <div class="sheet-title">
            {{ actionSheetTarget.kind === 'category' ? actionSheetTarget.item.name : actionSheetTarget.item.title }}
          </div>
          <div class="sheet-actions">
            <button type="button" class="sheet-action-btn" @click="triggerActionEdit">
              <Pencil :size="20" />
              <span>{{ actionSheetTarget.kind === 'category' ? 'Настроить раздел' : 'Настроить чат' }}</span>
            </button>
            <button
              v-if="actionSheetTarget.kind === 'thread'"
              type="button"
              class="sheet-action-btn"
              @click="triggerActionMoveThread"
            >
              <FolderInput :size="20" />
              <span>Перенести в раздел</span>
            </button>
            <button type="button" class="sheet-action-btn sheet-action-btn--danger" @click="triggerActionDelete">
              <Trash2 :size="20" />
              <span>Удалить</span>
            </button>
          </div>
        </div>
      </div>

      <!-- GEMINI-STYLE MOVE THREAD TO SECTION SHEET -->
      <div v-if="showMoveThreadSheet" class="modal-backdrop" @click="showMoveThreadSheet = false">
        <div class="modal-card modal-card--sheet" role="dialog" aria-modal="true" @click.stop>
          <div class="sheet-title">Перенести в раздел</div>
          <div class="sheet-actions">
            <button
              v-for="cat in categories"
              :key="cat.id"
              type="button"
              class="sheet-action-btn"
              :class="{ 'sheet-action-btn--active': movingThreadTarget?.category_id === cat.id }"
              :disabled="movingThreadSaving"
              @click="moveThreadToCategory(cat.id)"
            >
              <Folder :size="20" />
              <span class="sheet-action-label">{{ cat.name }}</span>
              <Check v-if="movingThreadTarget?.category_id === cat.id" :size="18" class="sheet-check-icon" />
            </button>
          </div>
        </div>
      </div>

      <div v-if="showCatForm" class="modal-backdrop" @click="showCatForm = false">
        <div class="modal-card modal-card--wide" role="dialog" aria-modal="true" @click.stop>
          <div class="modal-head">
            <h3>{{ editingCatId ? 'Настроить раздел' : 'Новый раздел' }}</h3>
            <button type="button" class="icon-tap-btn" @click="showCatForm = false">
              <X :size="20" />
            </button>
          </div>
          <div class="modal-body">
            <label class="mem-field">
              <span>Название</span>
              <input v-model="catName" type="text" placeholder="Например: Общее, Работа, Проекты" />
            </label>
            <label class="mem-field">
              <span>Локальные инструкции раздела</span>
              <textarea
                v-model="catPrompt"
                rows="4"
                class="mem-textarea mem-textarea--sm"
                placeholder="Стиль и правила ответов для всех чатов в этом разделе…"
              />
            </label>
            <div class="mem-field">
              <span>Память и области знаний</span>
              <button type="button" class="mem-picker-trigger" @click="openMemoryPicker('category')">
                <div class="mem-picker-trigger-info">
                  <span class="mem-picker-trigger-title">Выбрать файлы и области</span>
                  <span class="mem-picker-trigger-meta">{{ memorySummaryText(catPinnedDocIds, catRagScopes) }}</span>
                </div>
                <ChevronRight :size="18" class="mem-picker-trigger-arrow" />
              </button>
            </div>
            <label class="mem-field">
              <span>Модель по умолчанию (необязательно)</span>
              <select v-model="catModelOverride" class="mem-select">
                <option value="">По умолчанию (системная)</option>
                <option value="gemini-4-hydrogen">gemini-4-hydrogen</option>
                <option value="gemini-3.8-flash">gemini-3.8-flash</option>
                <option value="gemini-3.5-flash-lite">gemini-3.5-flash-lite</option>
              </select>
            </label>
          </div>
          <div class="mem-editor-actions">
            <button type="button" class="topbar-pill-btn" @click="showCatForm = false">Отмена</button>
            <button type="button" class="btn-primary" :disabled="savingCat || !catName.trim()" @click="submitCategoryForm">
              <Save :size="16" />
              <span>Сохранить</span>
            </button>
          </div>
        </div>
      </div>

      <div v-if="showThreadForm" class="modal-backdrop" @click="showThreadForm = false">
        <div class="modal-card modal-card--wide" role="dialog" aria-modal="true" @click.stop>
          <div class="modal-head">
            <h3>Настроить чат</h3>
            <button type="button" class="icon-tap-btn" @click="showThreadForm = false">
              <X :size="20" />
            </button>
          </div>
          <div class="modal-body">
            <label class="mem-field">
              <span>Название</span>
              <input v-model="threadSettingsTitle" type="text" placeholder="Название чата" />
            </label>
            <label class="mem-field">
              <span>Раздел</span>
              <select v-model="threadSettingsCategoryId" class="mem-select">
                <option v-for="c in categories" :key="c.id" :value="c.id">{{ c.name }}</option>
              </select>
            </label>
            <label class="mem-field">
              <span>Локальные инструкции чата (необязательно)</span>
              <textarea
                v-model="threadSettingsPrompt"
                rows="4"
                class="mem-textarea mem-textarea--sm"
                placeholder="Особые инструкции только для этого чата…"
              />
            </label>
            <div class="mem-field">
              <span>Память и области знаний (переопределяют раздел)</span>
              <button type="button" class="mem-picker-trigger" @click="openMemoryPicker('thread')">
                <div class="mem-picker-trigger-info">
                  <span class="mem-picker-trigger-title">Выбрать файлы и области</span>
                  <span class="mem-picker-trigger-meta">{{ memorySummaryText(threadSettingsPinnedDocIds, threadSettingsRagScopes) }}</span>
                </div>
                <ChevronRight :size="18" class="mem-picker-trigger-arrow" />
              </button>
            </div>
            <label class="mem-field">
              <span>Модель для этого чата</span>
              <select v-model="threadSettingsModelOverride" class="mem-select">
                <option value="">Наследовать из раздела</option>
                <option value="gemini-4-hydrogen">gemini-4-hydrogen</option>
                <option value="gemini-3.8-flash">gemini-3.8-flash</option>
                <option value="gemini-3.5-flash-lite">gemini-3.5-flash-lite</option>
              </select>
            </label>
          </div>
          <div class="mem-editor-actions">
            <button type="button" class="topbar-pill-btn" @click="showThreadForm = false">Отмена</button>
            <button
              type="button"
              class="btn-primary"
              :disabled="savingThreadSettings || !threadSettingsTitle.trim()"
              @click="submitThreadSettingsForm"
            >
              <Save :size="16" />
              <span>Сохранить</span>
            </button>
          </div>
        </div>
      </div>

      <!-- SEPARATE FULL-HEIGHT MEMORY & RAG PICKER SHEET -->
      <div v-if="memoryPickerTarget" class="modal-backdrop modal-backdrop--top" @click="closeMemoryPicker">
        <div class="modal-card modal-card--full" role="dialog" aria-modal="true" @click.stop>
          <div class="modal-head">
            <h3>Память и области знаний</h3>
            <button type="button" class="icon-tap-btn" @click="closeMemoryPicker">
              <X :size="20" />
            </button>
          </div>
          <div class="mem-picker-toolbar">
            <div class="mem-picker-search-wrap">
              <Search :size="16" class="mem-picker-search-icon" />
              <input
                v-model="memoryPickerSearch"
                type="text"
                class="mem-picker-search"
                placeholder="Поиск по темам и файлам…"
              />
            </div>
            <div v-if="activePickerRagScopes.length > 0" class="rag-active-chips">
              <button
                v-for="scope in activePickerRagScopes"
                :key="scope"
                type="button"
                class="rag-chip"
                @click="toggleActivePickerScope(scope)"
              >
                <span>{{ memoryFolderLabel(scope) }}</span>
                <X :size="12" />
              </button>
            </div>
          </div>
          <div class="modal-body mem-picker-body">
            <div v-if="filteredMemoryFolderGroups.length > 0" class="mem-tree-list">
              <div v-for="group in filteredMemoryFolderGroups" :key="group.key" class="mem-tree-group">
                <div class="mem-tree-group-head">
                  <button
                    type="button"
                    class="mem-tree-toggle"
                    @click="toggleMemoryFolder(group.key)"
                  >
                    <ChevronDown
                      :size="16"
                      class="mem-tree-chevron"
                      :class="{ 'mem-tree-chevron--open': isGroupExpandedInPicker(group.key) }"
                    />
                    <Folder :size="16" class="mem-tree-folder-icon" />
                    <span class="mem-tree-group-label">{{ group.label }}</span>
                    <span class="mem-tree-group-count">
                      {{ countPinnedInGroup(group, activePickerPinnedIds) ? `${countPinnedInGroup(group, activePickerPinnedIds)}/${group.docs.length}` : group.docs.length }}
                    </span>
                  </button>
                  <button
                    v-if="group.scopeValue"
                    type="button"
                    class="mem-scope-toggle-btn"
                    :class="{ 'mem-scope-toggle-btn--active': activePickerRagScopes.includes(group.scopeValue) }"
                    @click="toggleActivePickerScope(group.scopeValue)"
                  >
                    {{ activePickerRagScopes.includes(group.scopeValue) ? 'Вся область' : '+ Область' }}
                  </button>
                </div>
                <div v-if="isGroupExpandedInPicker(group.key)" class="mem-tree-docs">
                  <label
                    v-for="doc in group.docs"
                    :key="doc.id"
                    class="mem-tree-doc"
                  >
                    <input
                      type="checkbox"
                      :checked="activePickerPinnedIds.includes(doc.id)"
                      @change="toggleActivePickerDoc(doc.id)"
                    />
                    <div class="mem-tree-doc-info">
                      <span class="mem-tree-doc-title">{{ humanMemoryTitle(doc) }}</span>
                      <span v-if="humanMemoryDescription(doc)" class="mem-tree-doc-desc">
                        {{ humanMemoryDescription(doc) }}
                      </span>
                    </div>
                  </label>
                </div>
              </div>
            </div>
            <div v-else class="sidebar-empty mem-picker-empty">
              {{ memoryFiles.length === 0 ? 'В памяти пока нет файлов.' : 'Ничего не найдено.' }}
            </div>
            <div v-if="customRagScopes(activePickerRagScopes).length > 0" class="mem-tree-custom-hint">
              Прочие области: {{ customRagScopes(activePickerRagScopes).join(', ') }}
            </div>
          </div>
          <div class="mem-editor-actions mem-picker-footer">
            <button
              v-if="activePickerPinnedIds.length > 0 || activePickerRagScopes.length > 0"
              type="button"
              class="topbar-pill-btn"
              @click="clearActiveMemoryPicker"
            >
              Сбросить
            </button>
            <span v-else class="mem-picker-footer-summary">
              {{ memorySummaryText(activePickerPinnedIds, activePickerRagScopes) }}
            </span>
            <button type="button" class="btn-primary" @click="closeMemoryPicker">
              <Check :size="16" />
              <span>Готово</span>
            </button>
          </div>
        </div>
      </div>

      <!-- ATTACHED LINK PREVIEW SHEET -->
      <div v-if="previewingLink" class="modal-backdrop modal-backdrop--top" @click="previewingLink = null">
        <div class="modal-card modal-card--wide" role="dialog" aria-modal="true" @click.stop>
          <div class="modal-head">
            <h3>Предпросмотр ссылки</h3>
            <button type="button" class="icon-tap-btn" @click="previewingLink = null">
              <X :size="20" />
            </button>
          </div>
          <div class="modal-body">
            <div class="link-preview-meta">
              <div class="link-preview-title">{{ previewingLink.title }}</div>
              <div class="link-preview-url">{{ previewingLink.url }}</div>
              <div class="link-preview-badge-row">
                <span class="attach-chip-badge">{{ linkSourceLabel(previewingLink) }}</span>
                <span class="link-preview-chars">
                  В запрос к LLM уйдёт {{ (previewingLink.markdown || '').length }} симв.
                </span>
              </div>
            </div>
            <pre class="link-preview-text">{{ previewingLink.markdown || 'Текст не извлечён.' }}</pre>
          </div>
          <div class="mem-editor-actions">
            <button
              type="button"
              class="topbar-pill-btn"
              @click="resolveAndAttachLink(previewingLink.url, true); previewingLink = null"
            >
              <RefreshCw :size="15" />
              <span>Обновить</span>
            </button>
            <button
              type="button"
              class="btn-primary"
              @click="removeAttachedLink(previewingLink.url); previewingLink = null"
            >
              <Trash2 :size="15" />
              <span>Убрать</span>
            </button>
          </div>
        </div>
      </div>

      <div v-if="showBackupsModal" class="modal-backdrop" @click="showBackupsModal = false">
        <div class="modal-card modal-card--wide" role="dialog" aria-modal="true" @click.stop>
          <div class="modal-head">
            <h3>История: {{ selectedMemory ? humanMemoryTitle(selectedMemory) : '' }}</h3>
            <button type="button" class="icon-tap-btn" @click="showBackupsModal = false">
              <X :size="20" />
            </button>
          </div>
          <div v-if="backupsLoading" class="chat-center-muted">
            <Loader2 :size="18" class="spin-icon" />
            <span>Загрузка…</span>
          </div>
          <div v-else-if="backupsList.length === 0" class="sidebar-empty">
            Сохранённых версий пока нет.
          </div>
          <div v-else class="backups-list">
            <div v-for="b in backupsList" :key="b.id" class="backup-item">
              <div class="backup-head">
                <span class="backup-meta">
                  <strong>{{ b.source === 'drive' ? 'Google Диск' : 'Локально' }}</strong>
                  · {{ formatSyncTime(b.created_at) }}
                </span>
                <button
                  type="button"
                  class="topbar-pill-btn"
                  :disabled="restoringBackupId === b.id"
                  @click="restoreBackup(b)"
                >
                  <Loader2 v-if="restoringBackupId === b.id" :size="14" class="spin-icon" />
                  <RotateCcw v-else :size="14" />
                  <span>Вернуть</span>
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

/* DRAWER (GEMINI PROPORTIONS) */
.brain-sidebar {
  width: 300px;
  flex-shrink: 0;
  background: var(--bg-surface);
  border-right: 1px solid var(--border-subtle);
  display: flex;
  flex-direction: column;
  padding: 16px 14px;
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
  padding: 2px 4px 6px;
}

.sidebar-brand {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  font-weight: 700;
  font-size: 1.18rem;
  letter-spacing: -0.01em;
}

.accent-icon {
  color: var(--accent-primary);
}

.memory-switch-btn {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 14px;
  border-radius: 14px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-size: 1rem;
  font-weight: 500;
  text-align: left;
  min-height: 48px;
}

.memory-switch-btn--active {
  border-color: var(--accent-primary);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
}

.memory-switch-label {
  flex: 1;
}

.memory-switch-count {
  font-size: 0.85rem;
  color: var(--text-muted);
}

.sidebar-section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 0.85rem;
  font-weight: 500;
  color: var(--text-muted);
  padding: 8px 6px 2px;
}

.categories-list,
.threads-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.sidebar-empty {
  font-size: 0.92rem;
  color: var(--text-muted);
  padding: 10px 8px;
  line-height: 1.45;
}

.cat-row,
.thread-row {
  user-select: none;
  -webkit-user-select: none;
  -webkit-touch-callout: none;
  display: flex;
  align-items: center;
  gap: 2px;
  border-radius: 12px;
  padding-right: 4px;
  min-height: 46px;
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
  padding: 10px 12px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  text-align: left;
  font-size: 0.98rem;
  color: var(--text-primary);
}

.cat-name,
.thread-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.cat-count {
  font-size: 0.84rem;
  color: var(--text-muted);
}

.thread-rename-input {
  flex: 1;
  min-width: 0;
  padding: 8px 10px;
  border-radius: 10px;
  border: 1px solid var(--accent-primary);
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-size: 0.96rem;
}

.row-actions {
  display: inline-flex;
  align-items: center;
  opacity: 0.7;
}

.cat-row:hover .row-actions,
.thread-row:hover .row-actions {
  opacity: 1;
}

.sidebar-footer {
  margin-top: auto;
  padding-top: 10px;
}

.sidebar-new-chat-btn {
  width: 100%;
  min-height: 48px;
  border-radius: var(--radius-full);
  border: none;
  background: var(--accent-primary);
  color: var(--text-on-accent);
  font-size: 0.98rem;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
}

.icon-tap-btn {
  width: 40px;
  height: 40px;
  border-radius: var(--radius-full);
  border: none;
  background: transparent;
  color: var(--text-secondary);
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

.icon-tap-btn--sm {
  width: 34px;
  height: 34px;
}

.icon-tap-btn:hover:not(:disabled) {
  background: var(--bg-surface-hover);
  color: var(--text-primary);
}

.icon-tap-btn--active {
  color: var(--accent-primary-text);
  background: var(--accent-primary-soft);
}

.icon-tap-btn--danger:hover {
  color: var(--status-danger);
}

/* MAIN AREA */
.brain-main {
  position: relative;
  flex: 1;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.brain-topbar {
  min-height: 56px;
  padding: 6px 10px;
  border-bottom: 1px solid color-mix(in srgb, var(--border-subtle) 65%, transparent);
  background: var(--bg-canvas);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  flex-shrink: 0;
  width: 100%;
  box-sizing: border-box;
}

.topbar-left {
  display: flex;
  align-items: center;
  gap: 4px;
  flex: 1;
  min-width: 0;
}

.topbar-right {
  display: flex;
  align-items: center;
  gap: 2px;
  flex-shrink: 0;
}

.topbar-title {
  margin: 0;
  padding-left: 4px;
  font-size: 1.08rem;
  font-weight: 600;
  letter-spacing: -0.01em;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.topbar-pill-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 8px 14px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-primary);
  font-size: 0.9rem;
  font-weight: 500;
  white-space: nowrap;
}

/* FLOATING CIRCULAR TTS BUTTON (GEMINI TOP-RIGHT STYLE) */
.tts-float-corner {
  position: absolute;
  top: calc(64px + var(--safe-top));
  right: 14px;
  z-index: 25;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
}

.tts-float-circle {
  width: 44px;
  height: 44px;
  border-radius: var(--radius-full);
  border: none;
  background: var(--accent-primary);
  color: var(--text-on-accent);
  display: grid;
  place-items: center;
  box-shadow: 0 6px 18px rgba(0, 0, 0, 0.25);
}

.tts-float-circle:disabled {
  opacity: 0.85;
}

.tts-float-reset {
  width: 28px;
  height: 28px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  display: grid;
  place-items: center;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.18);
}

/* CHAT STREAM */
.chat-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  padding: 16px 18px 98px;
  display: flex;
  flex-direction: column;
}

.chat-center-muted {
  margin: auto;
  display: flex;
  align-items: center;
  gap: 10px;
  color: var(--text-muted);
  font-size: 1rem;
}

.chat-empty {
  margin: auto;
  max-width: 420px;
  text-align: center;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
}

.chat-empty-badge {
  width: 56px;
  height: 56px;
  border-radius: var(--radius-full);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  display: grid;
  place-items: center;
}

.chat-empty h2 {
  margin: 0;
  font-size: 1.5rem;
  font-weight: 600;
}

.chat-empty p {
  margin: 0;
  font-size: 1rem;
  line-height: 1.55;
  color: var(--text-secondary);
}

.chat-thread {
  width: 100%;
  max-width: 780px;
  margin: 0 auto;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  gap: 24px;
}

.msg-row {
  display: flex;
  align-items: flex-start;
  min-width: 0;
}

.msg-row--user {
  justify-content: flex-end;
}

.msg-bubble {
  min-width: 0;
  overflow: hidden;
  font-size: 1.02rem;
  line-height: 1.62;
}

.msg-row--user .msg-bubble {
  max-width: min(560px, 86%);
  padding: 12px 18px;
  border-radius: 24px;
  border-bottom-right-radius: 6px;
  background: var(--bg-surface-muted);
  border: 1px solid var(--border-subtle);
  color: var(--text-primary);
  font-size: 1rem;
  line-height: 1.5;
}

.msg-row--assistant .msg-bubble {
  width: 100%;
  padding: 0;
  background: transparent;
  border: none;
  color: var(--text-primary);
}

.msg-bubble--thinking {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  color: var(--text-muted);
  font-size: 1rem;
}

.msg-content {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
}

.msg-markdown {
  font-size: 1rem;
  line-height: 1.64;
  letter-spacing: -0.005em;
  color: var(--text-primary);
  word-break: break-word;
}

.msg-markdown :deep(.md-p) {
  margin: 0 0 12px;
}

.msg-markdown :deep(.md-p:last-child) {
  margin-bottom: 0;
}

.msg-markdown :deep(.md-h) {
  margin: 16px 0 8px;
  font-weight: 600;
  line-height: 1.35;
}

.msg-markdown :deep(.md-h--1) {
  font-size: 1.2rem;
}

.msg-markdown :deep(.md-h--2) {
  font-size: 1.1rem;
}

.msg-markdown :deep(.md-h--3) {
  font-size: 1.02rem;
}

.msg-markdown :deep(.md-list) {
  margin: 0 0 14px;
  padding-left: 22px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.msg-markdown :deep(.md-list:last-child) {
  margin-bottom: 0;
}

.msg-markdown :deep(.md-list li) {
  padding-left: 2px;
}

.msg-markdown :deep(strong) {
  font-weight: 600;
  color: var(--text-primary);
}

.msg-markdown :deep(.md-code) {
  font-family: var(--font-mono);
  font-size: 0.88em;
  padding: 2px 6px;
  border-radius: 7px;
  background: var(--bg-surface-muted);
  border: 1px solid var(--border-subtle);
  color: var(--text-primary);
}

.msg-assistant-body {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.md-card {
  border: 1px solid var(--border-subtle);
  border-radius: 16px;
  background: var(--bg-surface);
  overflow: hidden;
}

.md-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 12px;
  background: color-mix(in srgb, var(--bg-surface-muted) 80%, transparent);
  border-bottom: 1px solid var(--border-subtle);
}

.md-card-lang {
  font-size: 0.78rem;
  font-weight: 600;
  color: var(--text-secondary);
  letter-spacing: 0.02em;
}

.md-card-actions {
  display: flex;
  align-items: center;
  gap: 6px;
}

.md-card-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 10px;
  border-radius: 999px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-size: 0.76rem;
  font-weight: 500;
  font-family: inherit;
  cursor: pointer;
}

.md-card-btn:hover,
.md-card-btn:active {
  background: var(--bg-surface-hover);
}

.md-card-btn--done {
  border-color: color-mix(in srgb, var(--accent-primary) 55%, transparent);
  color: var(--accent-primary-text);
  background: var(--accent-primary-soft);
}

.md-card-pre {
  margin: 0;
  padding: 12px 14px;
  overflow-x: auto;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: var(--font-mono);
  font-size: 0.86rem;
  line-height: 1.5;
  color: var(--text-primary);
}

.md-card-rendered {
  padding: 12px 14px;
}

.msg-markdown :deep(.md-hr) {
  border: none;
  border-top: 1px solid var(--border-subtle);
  margin: 14px 0;
}

.msg-markdown :deep(.md-quote) {
  margin: 10px 0 14px;
  padding: 6px 12px;
  border-left: 3px solid var(--accent-primary);
  color: var(--text-secondary);
  background: color-mix(in srgb, var(--bg-surface-muted) 45%, transparent);
  border-radius: 0 10px 10px 0;
}

.msg-markdown :deep(.md-pre) {
  margin: 10px 0 14px;
  padding: 12px 14px;
  border-radius: 14px;
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  overflow-x: auto;
  font-family: var(--font-mono);
  font-size: 0.85rem;
  line-height: 1.5;
}

.msg-footer {
  margin-top: 12px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.msg-actions-row {
  display: flex;
  align-items: center;
  gap: 4px;
}

.msg-icon-btn {
  width: 40px;
  height: 40px;
  border-radius: var(--radius-full);
  border: none;
  background: transparent;
  color: var(--text-secondary);
  display: grid;
  place-items: center;
}

.model-chip {
  margin-left: 6px;
  padding: 3px 10px;
  border-radius: var(--radius-full);
  background: var(--bg-surface-muted);
  border: 1px solid var(--border-subtle);
  color: var(--text-muted);
  font-size: 0.74rem;
  font-weight: 500;
  line-height: 1.3;
  max-width: 190px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.msg-icon-btn--right {
  margin-left: auto;
}

.msg-icon-btn:hover:not(:disabled) {
  background: var(--bg-surface-hover);
  color: var(--text-primary);
}

.msg-icon-btn--active {
  color: var(--accent-primary-text);
  background: var(--accent-primary-soft);
}

.msg-meta-pills {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  min-width: 0;
  max-width: 100%;
}

.meta-pill,
.note-link-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 10px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 0.78rem;
  max-width: 100%;
  min-width: 0;
  overflow: hidden;
}

.meta-pill--mem {
  color: var(--accent-primary-text);
}

.meta-pill-icon {
  flex-shrink: 0;
}

.meta-pill-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mem-suggestions {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.mem-sug-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 14px;
  border-radius: 16px;
  background: var(--accent-primary-soft);
  border: 1px solid color-mix(in srgb, var(--accent-primary) 28%, transparent);
}

.mem-sug-info {
  display: flex;
  flex-direction: column;
  gap: 3px;
  font-size: 0.88rem;
  min-width: 0;
}

.mem-sug-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 8px 14px;
  border: none;
  border-radius: var(--radius-full);
  background: var(--accent-primary);
  color: var(--text-on-accent);
  font-size: 0.86rem;
  font-weight: 600;
  flex-shrink: 0;
}

.mem-sug-btn:disabled {
  opacity: 0.7;
}

/* COMPOSER (GEMINI PILL) */
.composer-wrap {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 20;
  padding: 22px 14px 12px;
  background: linear-gradient(
    to bottom,
    transparent 0%,
    color-mix(in srgb, var(--bg-canvas) 88%, transparent) 42%,
    var(--bg-canvas) 100%
  );
  pointer-events: none;
}

.composer {
  pointer-events: auto;
  max-width: 780px;
  margin: 0 auto;
  min-height: 54px;
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 5px 8px 5px 8px;
  border-radius: 28px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.22);
}

.composer--recording {
  border-color: var(--status-danger);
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
  font-size: 1rem;
  line-height: 1.45;
  padding: 8px 0;
  font-family: inherit;
}

.recording-bar {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 6px 0;
  font-size: 1rem;
  color: var(--status-danger);
  font-weight: 600;
}

.rec-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: var(--status-danger);
  animation: rec-pulse 1.1s ease-in-out infinite;
}

@keyframes rec-pulse {
  0%, 100% { opacity: 1; transform: scale(1); }
  50% { opacity: 0.45; transform: scale(0.85); }
}

.composer-icon-btn {
  width: 42px;
  height: 42px;
  border-radius: var(--radius-full);
  border: none;
  background: transparent;
  color: var(--text-secondary);
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

.composer-icon-btn:hover:not(:disabled) {
  background: var(--bg-surface-hover);
  color: var(--text-primary);
}

.composer-icon-btn:disabled {
  opacity: 0.5;
}

.composer-icon-btn--danger {
  color: var(--status-danger);
}

.send-btn {
  width: 42px;
  height: 42px;
  border-radius: var(--radius-full);
  border: none;
  background: var(--accent-primary);
  color: var(--text-on-accent);
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

.send-btn:disabled {
  opacity: 0.5;
}

.send-btn--stop {
  background: var(--status-danger);
}

/* MEMORY PANEL (HUMAN-FRIENDLY) */
.memory-pane {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.memory-workspace {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: 320px 1fr;
  overflow: hidden;
}

.memory-files-col {
  border-right: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-height: 0;
  overflow: hidden;
}

.memory-sync-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 10px 8px 14px;
  border-radius: 14px;
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  font-size: 0.88rem;
  color: var(--text-secondary);
}

.sync-info-line {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.sync-icon {
  color: var(--accent-primary);
  flex-shrink: 0;
}

.sync-dot {
  width: 8px;
  height: 8px;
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

.memory-search-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.memory-search-box {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 14px;
  height: 44px;
  border-radius: var(--radius-full);
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
}

.search-icon {
  color: var(--text-muted);
  flex-shrink: 0;
}

.memory-search-box input {
  flex: 1;
  min-width: 0;
  border: none;
  outline: none;
  background: transparent;
  color: var(--text-primary);
  font-size: 0.96rem;
}

.memory-list-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-bottom: 8px;
}

.memory-file-item {
  text-align: left;
  padding: 13px 14px;
  border-radius: 16px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.memory-file-item--active {
  border-color: var(--accent-primary);
  background: var(--accent-primary-soft);
}

.mf-top {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}

.mf-title {
  font-size: 0.98rem;
  font-weight: 600;
  color: var(--text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mf-folder {
  font-size: 0.78rem;
  color: var(--text-muted);
  flex-shrink: 0;
}

.mf-desc {
  font-size: 0.86rem;
  color: var(--text-secondary);
  line-height: 1.4;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.mf-status-row {
  margin-top: 2px;
  font-size: 0.78rem;
}

.mf-warn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--status-danger);
}

.mf-pending {
  color: var(--accent-primary-text);
}

.memory-editor-col {
  padding: 18px;
  display: flex;
  flex-direction: column;
  gap: 14px;
  overflow-y: auto;
  background: var(--bg-canvas);
}

.mem-conflict-banner {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 14px;
  border-radius: 14px;
  border: 1px solid color-mix(in srgb, var(--status-danger) 35%, transparent);
  background: color-mix(in srgb, var(--status-danger) 10%, transparent);
  color: var(--status-danger);
  font-size: 0.9rem;
}

.mem-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 0.88rem;
  font-weight: 500;
  color: var(--text-secondary);
}

.mem-field input,
.mem-textarea {
  padding: 12px 14px;
  border-radius: 14px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-primary);
  font-size: 1rem;
  font-family: inherit;
  line-height: 1.5;
}

.mem-field--grow {
  flex: 1;
  min-height: 240px;
}

.mem-textarea {
  flex: 1;
  min-height: 240px;
  resize: vertical;
}

.mem-textarea--sm {
  min-height: 100px;
}

.mem-advanced {
  font-size: 0.86rem;
  color: var(--text-muted);
}

.mem-advanced summary {
  cursor: pointer;
  padding: 4px 0;
}

.mem-field--nested {
  margin-top: 8px;
}

.mem-editor-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-top: 4px;
}

.mem-actions-left {
  display: flex;
  align-items: center;
  gap: 8px;
}

.btn-primary {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  min-height: 44px;
  padding: 0 20px;
  border: none;
  border-radius: var(--radius-full);
  background: var(--accent-primary);
  color: var(--text-on-accent);
  font-size: 0.94rem;
  font-weight: 600;
}

.btn-primary--round {
  width: 44px;
  height: 44px;
  padding: 0;
  flex-shrink: 0;
}

.btn-ghost-danger {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 42px;
  padding: 0 14px;
  border-radius: var(--radius-full);
  border: none;
  background: transparent;
  color: var(--status-danger);
  font-size: 0.92rem;
  font-weight: 500;
}

/* MODALS (GEMINI BOTTOM-SHEET STYLE) */
@keyframes sheetSlideUp {
  from {
    transform: translateY(32px);
    opacity: 0;
  }
  to {
    transform: translateY(0);
    opacity: 1;
  }
}

.modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 80;
  background: rgba(9, 12, 16, 0.6);
  display: flex;
  align-items: flex-end;
  justify-content: center;
  padding: 0;
}

.modal-card {
  position: relative;
  width: min(560px, 100%);
  max-height: calc(100dvh - 36px - var(--safe-top, 0px));
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-bottom: none;
  border-radius: 28px 28px 0 0;
  padding: 12px 20px calc(20px + var(--safe-bottom, 0px));
  display: flex;
  flex-direction: column;
  gap: 14px;
  overflow: hidden;
  box-shadow: 0 -10px 36px rgba(0, 0, 0, 0.35);
  animation: sheetSlideUp 0.2s cubic-bezier(0.22, 1, 0.36, 1);
}

.modal-card::before {
  content: '';
  width: 38px;
  height: 4px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--text-secondary) 45%, transparent);
  align-self: center;
  flex-shrink: 0;
  margin-bottom: 2px;
}

.modal-card--wide {
  width: min(640px, 100%);
  max-height: calc(100dvh - 36px - var(--safe-top, 0px));
}

.modal-card--sheet {
  padding-top: 12px;
  padding-left: 12px;
  padding-right: 12px;
  gap: 6px;
}

.sheet-title {
  padding: 4px 14px 6px;
  font-size: 0.88rem;
  font-weight: 500;
  color: var(--text-secondary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.sheet-actions {
  display: flex;
  flex-direction: column;
  gap: 2px;
  max-height: 60dvh;
  overflow-y: auto;
  -webkit-overflow-scrolling: touch;
}

.sheet-action-btn {
  display: flex;
  align-items: center;
  gap: 16px;
  width: 100%;
  padding: 15px 16px;
  border: none;
  border-radius: 16px;
  background: transparent;
  color: var(--text-primary);
  font-size: 1rem;
  font-weight: 500;
  font-family: inherit;
  text-align: left;
  cursor: pointer;
  transition: background 0.14s ease;
}

.sheet-action-btn:hover:not(:disabled),
.sheet-action-btn:active:not(:disabled) {
  background: var(--bg-surface-hover);
}

.sheet-action-btn--active {
  color: var(--accent-primary-text);
  background: var(--accent-primary-soft);
}

.sheet-action-btn--danger {
  color: var(--status-danger);
}

.sheet-action-label {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.sheet-check-icon {
  flex-shrink: 0;
}

.modal-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  -webkit-overflow-scrolling: touch;
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding-right: 2px;
}

.modal-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-shrink: 0;
}

.modal-card > .mem-editor-actions {
  flex-shrink: 0;
}

.modal-head h3 {
  margin: 0;
  font-size: 1.12rem;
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
  border-radius: 16px;
  background: var(--bg-canvas);
  padding: 12px;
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
  font-size: 0.86rem;
  color: var(--text-secondary);
}

.backup-preview {
  margin: 0;
  font-size: 0.82rem;
  font-family: inherit;
  white-space: pre-wrap;
  word-break: break-word;
  color: var(--text-muted);
  max-height: 150px;
  overflow-y: auto;
}

.mobile-only {
  display: none;
}

@media (max-width: 819px) {
  .mobile-only {
    display: grid;
  }

  .brain-topbar {
    padding-top: calc(8px + var(--safe-top));
    min-height: calc(56px + var(--safe-top));
  }

  .sidebar-backdrop {
    display: block;
    position: fixed;
    inset: 0;
    z-index: 45;
    background: rgba(9, 12, 16, 0.5);
  }

  .brain-sidebar {
    position: fixed;
    top: 0;
    bottom: 0;
    left: 0;
    z-index: 50;
    width: min(316px, 88vw);
    transform: translateX(-100%);
    transition: transform 0.22s ease;
    padding-top: calc(16px + var(--safe-top));
    padding-bottom: calc(16px + var(--safe-bottom));
  }

  .brain-sidebar--open {
    transform: translateX(0);
  }

  .memory-workspace {
    grid-template-columns: 1fr;
  }

  .memory-pane--list .memory-editor-col {
    display: none;
  }

  .memory-pane--editor .memory-files-col {
    display: none;
  }

  .memory-files-col {
    border-right: none;
  }
}

.topbar-space-badge {
  flex-shrink: 0;
  padding: 3px 10px;
  border-radius: var(--radius-full);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-size: 0.74rem;
  font-weight: 600;
  max-width: 130px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.outbox-card {
  padding: 13px 15px;
  border-radius: 18px;
  border: 1px solid color-mix(in srgb, var(--status-danger) 40%, transparent);
  background: color-mix(in srgb, var(--status-danger) 8%, var(--bg-surface));
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.outbox-head {
  display: flex;
  align-items: center;
  gap: 7px;
  font-size: 0.84rem;
  font-weight: 600;
  color: var(--status-danger);
}

.outbox-warn-icon {
  flex-shrink: 0;
}

.outbox-meta-chip {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 2px 7px;
  border-radius: var(--radius-full);
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  color: var(--text-secondary);
  font-size: 0.74rem;
}

.outbox-text {
  margin: 0;
  font-size: 0.94rem;
  line-height: 1.45;
  color: var(--text-primary);
  white-space: pre-wrap;
  word-break: break-word;
}

.outbox-error {
  margin: 0;
  font-size: 0.82rem;
  color: var(--text-muted);
}

.outbox-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.outbox-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 7px 12px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-primary);
  font-size: 0.82rem;
  font-weight: 500;
}

.outbox-btn--primary {
  border: none;
  background: var(--accent-primary);
  color: var(--text-on-accent);
}

.outbox-btn--danger {
  margin-left: auto;
  color: var(--status-danger);
}

.composer-attachments {
  pointer-events: auto;
  max-width: 780px;
  margin: 0 auto 8px;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.attach-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-width: 100%;
  padding: 5px 8px 5px 10px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-primary);
  font-size: 0.8rem;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.14);
}

.attach-chip--link {
  border-color: color-mix(in srgb, var(--accent-primary) 35%, transparent);
}

.attach-chip-icon {
  color: var(--accent-primary);
  flex-shrink: 0;
}

.attach-thumb {
  width: 22px;
  height: 22px;
  border-radius: 6px;
  object-fit: cover;
  flex-shrink: 0;
}

.msg-user-body {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.msg-sent-links {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.msg-sent-link-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  max-width: 100%;
  padding: 4px 9px;
  border-radius: 999px;
  border: 1px solid color-mix(in srgb, var(--border-subtle) 90%, transparent);
  background: color-mix(in srgb, var(--bg-canvas) 70%, transparent);
  color: var(--text-secondary);
  font-size: 0.78rem;
}

.msg-sent-link-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 220px;
}

.attach-chip-preview-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  padding: 0;
  border: none;
  background: transparent;
  color: inherit;
  font: inherit;
  cursor: pointer;
}

.link-preview-meta {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.link-preview-title {
  font-size: 0.98rem;
  font-weight: 600;
  color: var(--text-primary);
}

.link-preview-url {
  font-size: 0.8rem;
  color: var(--text-secondary);
  word-break: break-all;
}

.link-preview-badge-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.link-preview-chars {
  font-size: 0.8rem;
  color: var(--text-secondary);
}

.link-preview-text {
  margin: 0;
  padding: 12px;
  border-radius: 14px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-size: 0.82rem;
  line-height: 1.45;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: inherit;
}

.attach-chip-text {
  max-width: 160px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.attach-chip-badge {
  font-size: 0.7rem;
  color: var(--text-muted);
  background: var(--bg-surface-muted);
  padding: 1px 6px;
  border-radius: var(--radius-full);
  flex-shrink: 0;
}

.attach-chip-action {
  width: 22px;
  height: 22px;
  border: none;
  border-radius: var(--radius-full);
  background: transparent;
  color: var(--text-secondary);
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

.attach-chip-action:hover {
  background: var(--bg-surface-hover);
  color: var(--text-primary);
}

.rag-active-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 6px;
}

.rag-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 10px;
  border-radius: 999px;
  border: 1px solid color-mix(in srgb, var(--accent-primary) 45%, transparent);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-size: 0.82rem;
  font-weight: 500;
  cursor: pointer;
}

.modal-backdrop--top {
  z-index: 95;
}

.modal-card--full {
  width: min(640px, 100%);
  height: calc(100dvh - 44px - var(--safe-top, 0px));
  max-height: calc(100dvh - 44px - var(--safe-top, 0px));
}

.mem-picker-trigger {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  width: 100%;
  padding: 13px 14px;
  border-radius: 14px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-family: inherit;
  text-align: left;
  cursor: pointer;
  transition: background 0.14s ease, border-color 0.14s ease;
}

.mem-picker-trigger:hover,
.mem-picker-trigger:active {
  background: var(--bg-surface-hover);
}

.mem-picker-trigger-info {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.mem-picker-trigger-title {
  font-size: 0.94rem;
  font-weight: 500;
  color: var(--text-primary);
}

.mem-picker-trigger-meta {
  font-size: 0.82rem;
  color: var(--text-secondary);
}

.mem-picker-trigger-arrow {
  flex-shrink: 0;
  color: var(--text-secondary);
}

.mem-picker-toolbar {
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex-shrink: 0;
}

.mem-picker-search-wrap {
  position: relative;
  display: flex;
  align-items: center;
}

.mem-picker-search-icon {
  position: absolute;
  left: 12px;
  color: var(--text-secondary);
  pointer-events: none;
}

.mem-picker-search {
  width: 100%;
  padding: 10px 12px 10px 36px;
  border-radius: 14px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-size: 0.94rem;
  font-family: inherit;
}

.mem-picker-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  -webkit-overflow-scrolling: touch;
  overscroll-behavior: contain;
}

.mem-tree-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-bottom: 12px;
}

.mem-picker-empty {
  padding: 28px 12px;
  text-align: center;
}

.mem-picker-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.mem-picker-footer-summary {
  font-size: 0.84rem;
  color: var(--text-secondary);
}

.mem-tree-group {
  border-radius: 12px;
  border: 1px solid color-mix(in srgb, var(--border-subtle) 80%, transparent);
  background: var(--bg-surface);
  overflow: hidden;
}

.mem-tree-group-head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
}

.mem-tree-toggle {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 8px;
  border: none;
  background: transparent;
  color: var(--text-primary);
  font-size: 0.92rem;
  font-weight: 600;
  font-family: inherit;
  text-align: left;
  padding: 2px 0;
  cursor: pointer;
}

.mem-tree-chevron {
  flex-shrink: 0;
  color: var(--text-secondary);
  transform: rotate(-90deg);
  transition: transform 0.16s ease;
}

.mem-tree-chevron--open {
  transform: rotate(0deg);
}

.mem-tree-folder-icon {
  flex-shrink: 0;
  color: var(--text-secondary);
}

.mem-tree-group-label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mem-tree-group-count {
  font-size: 0.78rem;
  font-weight: 500;
  color: var(--text-secondary);
  margin-left: auto;
  padding-right: 4px;
  flex-shrink: 0;
}

.mem-scope-toggle-btn {
  flex-shrink: 0;
  padding: 5px 10px;
  border-radius: 999px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  color: var(--text-secondary);
  font-size: 0.76rem;
  font-weight: 500;
  font-family: inherit;
  cursor: pointer;
  white-space: nowrap;
}

.mem-scope-toggle-btn--active {
  border-color: color-mix(in srgb, var(--accent-primary) 55%, transparent);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
}

.mem-tree-docs {
  display: flex;
  flex-direction: column;
  border-top: 1px solid color-mix(in srgb, var(--border-subtle) 65%, transparent);
  padding: 4px 6px;
  gap: 2px;
}

.mem-tree-doc {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 8px 8px;
  border-radius: 10px;
  cursor: pointer;
}

.mem-tree-doc:hover {
  background: var(--bg-surface-hover);
}

.mem-tree-doc input[type='checkbox'] {
  margin-top: 2px;
  flex-shrink: 0;
}

.mem-tree-doc-info {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.mem-tree-doc-title {
  font-size: 0.9rem;
  font-weight: 500;
  color: var(--text-primary);
  line-height: 1.3;
}

.mem-tree-doc-desc {
  font-size: 0.79rem;
  color: var(--text-secondary);
  line-height: 1.35;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.mem-tree-custom-hint {
  margin-top: 6px;
  font-size: 0.78rem;
  color: var(--text-secondary);
}

.mem-select {
  padding: 11px 14px;
  border-radius: 14px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-primary);
  font-size: 0.96rem;
  font-family: inherit;
}

.spin-icon {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

/* GEMINI-STYLE "+" ATTACHMENT MENU */
.attach-menu-wrap {
  position: relative;
  display: flex;
  align-items: center;
  flex-shrink: 0;
}

.composer-plus-btn {
  background: var(--bg-surface-muted);
  color: var(--text-primary);
  transition: transform 0.18s ease, background 0.18s ease;
}

.composer-plus-btn--open {
  transform: rotate(45deg);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
}

.attach-menu {
  position: absolute;
  left: 0;
  bottom: calc(100% + 12px);
  min-width: 248px;
  padding: 6px;
  border-radius: 20px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.32);
  display: flex;
  flex-direction: column;
  gap: 2px;
  z-index: 35;
}

.attach-menu-item {
  width: 100%;
  border: none;
  background: transparent;
  color: var(--text-primary);
  border-radius: 14px;
  padding: 10px 12px;
  display: flex;
  align-items: center;
  gap: 12px;
  text-align: left;
  transition: background 0.15s ease;
}

.attach-menu-item:hover {
  background: var(--bg-surface-hover);
}

.attach-menu-icon {
  width: 36px;
  height: 36px;
  border-radius: 12px;
  background: var(--bg-surface-muted);
  color: var(--text-primary);
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

.attach-menu-icon--drive {
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
}

.attach-menu-copy {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}

.attach-menu-copy strong {
  font-size: 0.94rem;
  font-weight: 600;
  line-height: 1.25;
}

.attach-menu-copy small {
  font-size: 0.78rem;
  color: var(--text-muted);
  line-height: 1.25;
}

/* GOOGLE DRIVE PICKER MODAL */
.drive-modal-title {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.drive-empty-state {
  padding: 24px 16px;
  border-radius: 16px;
  border: 1px dashed var(--border-subtle);
  background: var(--bg-canvas);
  text-align: center;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  color: var(--text-secondary);
  font-size: 0.92rem;
  line-height: 1.5;
}

.drive-empty-state p {
  margin: 0;
  max-width: 380px;
}

.drive-list-loading {
  padding: 24px 0;
}

.drive-files-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 52vh;
  overflow-y: auto;
  padding-right: 2px;
}

.drive-file-row {
  width: 100%;
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  color: var(--text-primary);
  border-radius: 14px;
  padding: 10px 12px;
  display: flex;
  align-items: center;
  gap: 12px;
  text-align: left;
  transition: border-color 0.15s ease, background 0.15s ease;
}

.drive-file-row:hover:not(:disabled) {
  border-color: var(--accent-primary);
  background: var(--bg-surface-hover);
}

.drive-file-row:disabled {
  opacity: 0.65;
}

.drive-file-icon {
  width: 36px;
  height: 36px;
  border-radius: 10px;
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

.drive-file-info {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.drive-file-name {
  font-size: 0.94rem;
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.drive-file-meta {
  font-size: 0.78rem;
  color: var(--text-muted);
}

.drive-file-add {
  color: var(--text-secondary);
  flex-shrink: 0;
}
</style>
