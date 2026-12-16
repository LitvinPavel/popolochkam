<script setup lang="ts">
import { computed, onUnmounted, ref, shallowRef, watch } from 'vue'
import {
  AlertTriangle,
  ArrowUpRight,
  Calendar,
  CalendarPlus,
  Check,
  CheckSquare,
  ChevronDown,
  ChevronUp,
  Copy,
  Download,
  GitBranch,
  GitMerge,
  History,
  Lightbulb,
  ListChecks,
  Loader2,
  Mic,
  Pause,
  Pencil,
  Play,
  Plus,
  RotateCcw,
  Send,
  SlidersHorizontal,
  Sparkles,
  Square,
  Trash2,
  Users,
  X
} from 'lucide-vue-next'
import { useRecorder } from '@/composables/useRecorder'
import { QUICK_TAGS } from '@/data/mockNotes'
import type { RecordedAudio } from '@/services/audio/RecorderService'
import type { NotePatchPayload, RelatedNoteRef } from '@/services/sync/ApiSyncTransport'
import { useNotesStore, type NoteProcessingStep } from '@/stores/notesStore'
import { useSpacesStore } from '@/stores/spacesStore'
import type { ActionItem, Note, NoteActivityItem, NoteKind } from '@/types/note'
import {
  downloadNoteIcs,
  formatDueAt,
  formatDuration,
  formatRecordedAt,
  fromDatetimeLocalValue,
  getNoteLifecycleStages,
  isDueOverdue,
  noteListToClipboardText,
  noteToMarkdown,
  resolveNoteKind,
  sourceLabel,
  statusLabel,
  toDatetimeLocalValue
} from '@/utils/formatters'

interface Props {
  note: Note
  showClose?: boolean
  processingStep?: NoteProcessingStep | null
  resolveAudio?: (note: Note) => Promise<string | null>
}

interface Emits {
  close: []
  toggleAction: [noteId: string, itemId: string]
  addAction: [noteId: string, text: string]
  append: [noteId: string, payload: { text?: string; audio?: RecordedAudio }]
  updateNote: [noteId: string, patch: NotePatchPayload]
  transcribe: [noteId: string]
  structure: [noteId: string, tags?: string[]]
  reprocess: [noteId: string, tags?: string[]]
  delete: [noteId: string]
  selectNote: [noteId: string]
}

const props = withDefaults(defineProps<Props>(), {
  showClose: false,
  processingStep: null,
  resolveAudio: undefined
})
const emit = defineEmits<Emits>()

const notesStore = useNotesStore()
const spacesStore = useSpacesStore()
const appendRecorder = useRecorder()

const showSecondary = shallowRef(false)
const showTranscript = shallowRef(false)
const showMergeComparison = shallowRef(false)
const mergeBusy = shallowRef(false)
const showManualMerge = shallowRef(false)
const manualMergeQuery = shallowRef('')
const selectedMergeTargetId = shallowRef<string | null>(null)
const showActivity = shallowRef(false)
const activityLoading = shallowRef(false)
const activityItems = ref<NoteActivityItem[]>([])
const relatedNotes = ref<RelatedNoteRef[]>([])
const relatedLoading = shallowRef(false)

const isPlaying = shallowRef(false)
const audioProgressPct = shallowRef(0)
const copiedListToast = shallowRef(false)
const copiedMdToast = shallowRef(false)
const calendarAddedToast = shallowRef(false)
const confirmDelete = shallowRef(false)

const newActionText = shallowRef('')
const appendText = shallowRef('')

const isEditing = shallowRef(false)
const draftTitle = shallowRef('')
const draftSummary = shallowRef('')
const draftTagsInput = shallowRef('')
const draftSpaceId = shallowRef<string | null>(null)
const draftDueAt = shallowRef('')
const draftActions = ref<ActionItem[]>([])

let audioEl: HTMLAudioElement | null = null
let activeObjectUrl: string | null = null
let deleteConfirmTimer: ReturnType<typeof setTimeout> | null = null

const isBusy = computed(() => Boolean(props.processingStep))
const isAppending = computed(() => props.processingStep === 'appending')

const AUDIO_RETENTION_DAYS = 7
const isAudioExpired = computed(() => {
  if (props.note.audio_expired) return true
  if (props.note.id.startsWith('local-')) return false
  if (props.note.audio_url?.startsWith('idb://') || props.note.audio_url?.startsWith('mock://')) {
    return false
  }
  if (props.note.duration_sec !== null && !props.note.audio_url) {
    return true
  }
  const recordedMs = new Date(props.note.recorded_at).getTime()
  if (!Number.isNaN(recordedMs)) {
    const ageDays = (Date.now() - recordedMs) / (1000 * 60 * 60 * 24)
    if (ageDays > AUDIO_RETENTION_DAYS) return true
  }
  return false
})

const totalTasks = computed(() => props.note.action_items.length)
const doneTasks = computed(() => props.note.action_items.filter((a) => a.done).length)

const activeStatusText = computed(() => {
  if (props.processingStep === 'transcribing') return 'Расшифровка…'
  if (props.processingStep === 'structuring') return 'Обработка AI…'
  if (props.processingStep === 'appending') return 'Дополняю…'
  return statusLabel(props.note.status)
})

const statusTone = computed(() => {
  if (isBusy.value) return 'tone-info'
  switch (props.note.status) {
    case 'structured':
      return 'tone-success'
    case 'failed':
      return 'tone-danger'
    case 'pending_sync':
      return 'tone-muted'
    default:
      return 'tone-warning'
  }
})

const lifecycleStages = computed(() =>
  getNoteLifecycleStages(props.note.status, props.processingStep)
)

const refreshingStatus = shallowRef(false)

const diagnosticSummary = computed(() => {
  const updatedMs = new Date(props.note.updated_at).getTime()
  const diffSec = Number.isNaN(updatedMs)
    ? null
    : Math.max(0, Math.round((Date.now() - updatedMs) / 1000))
  const ageLabel =
    diffSec === null
      ? ''
      : diffSec < 60
        ? `${diffSec} сек`
        : diffSec < 3600
          ? `${Math.floor(diffSec / 60)} мин`
          : `${Math.floor(diffSec / 3600)} ч`
  const parts = [
    `Статус: ${props.note.status}`,
    ...(ageLabel ? [`в этом статусе: ${ageLabel}`] : []),
    `аудио: ${props.note.audio_url ? 'есть' : 'нет'}`,
    `расшифровка: ${props.note.raw_transcript?.trim() ? 'есть' : 'нет'}`
  ]
  return parts.join(' · ')
})

async function handleRefreshStatus() {
  if (refreshingStatus.value || props.note.id.startsWith('local-')) return
  refreshingStatus.value = true
  try {
    await notesStore.refreshSingleNote(props.note.id)
  } finally {
    refreshingStatus.value = false
  }
}

const activeKind = computed<NoteKind>(() => resolveNoteKind(props.note))
const isSingleTaskNote = computed(
  () => activeKind.value === 'task' && props.note.action_items.length === 1
)

function setNoteKind(kind: NoteKind) {
  if (activeKind.value === kind) return
  emit('updateNote', props.note.id, { kind })
}

async function handleConfirmMerge() {
  if (mergeBusy.value) return
  mergeBusy.value = true
  try {
    const merged = await notesStore.confirmNoteMerge(props.note.id)
    if (merged) {
      showMergeComparison.value = false
      emit('selectNote', merged.id)
    }
  } finally {
    mergeBusy.value = false
  }
}

async function handleDismissMerge() {
  if (mergeBusy.value) return
  mergeBusy.value = true
  try {
    await notesStore.dismissNoteMerge(props.note.id)
    showMergeComparison.value = false
  } finally {
    mergeBusy.value = false
  }
}

const manualMergeCandidates = computed(() => {
  const q = manualMergeQuery.value.trim().toLowerCase()
  const others = notesStore.sortedNotes.filter(
    (n) => n.id !== props.note.id && !n.id.startsWith('local-')
  )
  if (!q) return others.slice(0, 12)
  return others
    .filter((n) => {
      const hay = [n.title, n.summary, ...n.tags].join(' ').toLowerCase()
      return hay.includes(q)
    })
    .slice(0, 20)
})

const selectedMergeTarget = computed(() => {
  if (!selectedMergeTargetId.value) return null
  return (
    notesStore.notes.find((n) => n.id === selectedMergeTargetId.value) ?? null
  )
})

function toggleManualMerge() {
  showManualMerge.value = !showManualMerge.value
  if (!showManualMerge.value) {
    manualMergeQuery.value = ''
    selectedMergeTargetId.value = null
  }
}

async function handleManualMerge() {
  if (mergeBusy.value || !selectedMergeTargetId.value) return
  mergeBusy.value = true
  try {
    const merged = await notesStore.confirmNoteMerge(
      props.note.id,
      selectedMergeTargetId.value
    )
    if (merged) {
      showManualMerge.value = false
      manualMergeQuery.value = ''
      selectedMergeTargetId.value = null
      emit('selectNote', merged.id)
    }
  } finally {
    mergeBusy.value = false
  }
}

const unresolvedQuestions = computed(() =>
  (props.note.ai_questions ?? []).filter((q) => !q.resolved && q.text?.trim())
)

const CALENDAR_TAGS = new Set(['напоминание', 'встреча', 'событие', 'календарь', 'дело'])
const hasCalendarAction = computed(
  () =>
    Boolean(props.note.due_at) ||
    props.note.tags.some((t) => CALENDAR_TAGS.has(t.toLowerCase())) ||
    props.note.action_items.length > 0
)

function clearDeleteConfirm() {
  confirmDelete.value = false
  if (deleteConfirmTimer !== null) {
    clearTimeout(deleteConfirmTimer)
    deleteConfirmTimer = null
  }
}

function requestDelete() {
  if (!confirmDelete.value) {
    confirmDelete.value = true
    deleteConfirmTimer = setTimeout(() => {
      confirmDelete.value = false
      deleteConfirmTimer = null
    }, 3500)
    return
  }
  clearDeleteConfirm()
  emit('delete', props.note.id)
}

function resetAudioPlayer() {
  if (audioEl) {
    audioEl.pause()
    audioEl.src = ''
    audioEl = null
  }
  if (activeObjectUrl && activeObjectUrl.startsWith('blob:')) {
    URL.revokeObjectURL(activeObjectUrl)
  }
  activeObjectUrl = null
  isPlaying.value = false
  audioProgressPct.value = 0
}

async function loadRelated(noteId: string) {
  relatedLoading.value = true
  try {
    const items = await notesStore.fetchRelatedNotes(noteId)
    if (props.note.id === noteId) {
      relatedNotes.value = items
    }
  } finally {
    if (props.note.id === noteId) {
      relatedLoading.value = false
    }
  }
}

watch(
  () => props.note.id,
  (newId) => {
    resetAudioPlayer()
    clearDeleteConfirm()
    showSecondary.value = false
    showTranscript.value = false
    showMergeComparison.value = false
    mergeBusy.value = false
    showManualMerge.value = false
    manualMergeQuery.value = ''
    selectedMergeTargetId.value = null
    showActivity.value = false
    activityItems.value = []
    relatedNotes.value = []
    appendText.value = ''
    newActionText.value = ''
    if (appendRecorder.isRecording.value) {
      appendRecorder.cancel()
    }
    isEditing.value = false
    void loadRelated(newId)
  },
  { immediate: true }
)

onUnmounted(() => {
  resetAudioPlayer()
  clearDeleteConfirm()
  if (appendRecorder.isRecording.value) {
    appendRecorder.cancel()
  }
})

function startEditing() {
  draftTitle.value = props.note.title
  draftSummary.value = props.note.summary
  draftTagsInput.value = props.note.tags.join(', ')
  draftSpaceId.value = props.note.space_id ?? null
  draftDueAt.value = toDatetimeLocalValue(props.note.due_at)
  draftActions.value = props.note.action_items.map((a) => ({ ...a }))
  isEditing.value = true
}

function cancelEditing() {
  isEditing.value = false
}

function toggleDraftTag(tag: string) {
  const current = draftTagsInput.value
    .split(',')
    .map((t) => t.trim().replace(/^#/, ''))
    .filter(Boolean)
  const next = current.includes(tag)
    ? current.filter((t) => t !== tag)
    : [...current, tag]
  draftTagsInput.value = next.join(', ')
}

function addDraftAction() {
  draftActions.value.push({
    id: `a-${Date.now().toString(36)}`,
    text: '',
    done: false
  })
}

function removeDraftAction(idx: number) {
  draftActions.value.splice(idx, 1)
}

function saveEdits() {
  const tags = draftTagsInput.value
    .split(',')
    .map((t) => t.trim().replace(/^#/, ''))
    .filter(Boolean)
  const actionItems = draftActions.value
    .map((a) => ({ ...a, text: a.text.trim() }))
    .filter((a) => a.text.length > 0)

  emit('updateNote', props.note.id, {
    title: draftTitle.value.trim() || props.note.title,
    summary: draftSummary.value.trim(),
    tags: [...new Set(tags)],
    action_items: actionItems,
    due_at: fromDatetimeLocalValue(draftDueAt.value),
    ...(spacesStore.spaces.length > 0 ? { space_id: draftSpaceId.value } : {})
  })
  isEditing.value = false
}

function handleAddQuickAction() {
  const text = newActionText.value.trim()
  if (!text) return
  emit('addAction', props.note.id, text)
  newActionText.value = ''
}

function handleAppendText() {
  const text = appendText.value.trim()
  if (!text || isBusy.value) return
  emit('append', props.note.id, { text })
  appendText.value = ''
}

async function handleToggleAppendVoice() {
  if (isBusy.value) return
  if (!appendRecorder.isRecording.value) {
    await appendRecorder.start()
    return
  }
  const audio = await appendRecorder.stop()
  if (!audio) return
  emit('append', props.note.id, { audio })
}

async function toggleActivity() {
  showActivity.value = !showActivity.value
  if (showActivity.value && activityItems.value.length === 0) {
    activityLoading.value = true
    try {
      activityItems.value = await notesStore.fetchNoteActivity(props.note.id)
    } finally {
      activityLoading.value = false
    }
  }
}

function activityLabel(action: string): string {
  switch (action) {
    case 'created':
      return 'создал(а) заметку'
    case 'append':
      return 'дополнил(а)'
    case 'edited':
      return 'отредактировал(а)'
    case 'action_added':
      return 'добавил(а) задачу'
    case 'action_completed':
      return 'выполнил(а) задачу'
    case 'action_reopened':
      return 'вернул(а) задачу'
    default:
      return action
  }
}

async function copyChecklist() {
  const text = noteListToClipboardText(props.note)
  await navigator.clipboard?.writeText(text)
  copiedListToast.value = true
  setTimeout(() => {
    copiedListToast.value = false
  }, 1600)
}

async function copyMarkdown() {
  await navigator.clipboard?.writeText(markdownContent.value)
  copiedMdToast.value = true
  setTimeout(() => {
    copiedMdToast.value = false
  }, 1600)
}

function addToCalendar() {
  downloadNoteIcs(props.note)
  calendarAddedToast.value = true
  setTimeout(() => {
    calendarAddedToast.value = false
  }, 1600)
}

async function togglePlayback() {
  if (!props.note.audio_url) return

  if (props.note.audio_url.startsWith('mock://')) {
    isPlaying.value = !isPlaying.value
    audioProgressPct.value = isPlaying.value ? 65 : 22
    return
  }

  if (isPlaying.value && audioEl) {
    audioEl.pause()
    isPlaying.value = false
    return
  }

  if (!audioEl) {
    const resolvedUrl = props.resolveAudio
      ? await props.resolveAudio(props.note)
      : props.note.audio_url
    if (!resolvedUrl) return

    activeObjectUrl = resolvedUrl
    audioEl = new Audio(resolvedUrl)
    audioEl.addEventListener('timeupdate', () => {
      if (!audioEl || !audioEl.duration || !Number.isFinite(audioEl.duration)) return
      audioProgressPct.value = Math.min(
        100,
        Math.round((audioEl.currentTime / audioEl.duration) * 100)
      )
    })
    audioEl.addEventListener('ended', () => {
      isPlaying.value = false
      audioProgressPct.value = 0
    })
  }

  await audioEl.play()
  isPlaying.value = true
}

const markdownContent = computed(() => noteToMarkdown(props.note))

function downloadMarkdown() {
  const blob = new Blob([markdownContent.value], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `${props.note.title.slice(0, 40).replace(/\s+/g, '_')}.md`
  link.click()
  URL.revokeObjectURL(url)
}
</script>

<template>
  <section class="detail-panel" aria-label="Детали заметки">
    <!-- 1. Шапка: статус, метаданные, действия редактирования/закрытия -->
    <header class="detail-header" :class="{ 'detail-header--sticky': showClose }">
      <div class="detail-meta">
        <span class="status-pill" :class="statusTone">
          <Loader2 v-if="isBusy" :size="11" class="spin-icon" />
          {{ activeStatusText }}
        </span>
        <span>{{ formatRecordedAt(note.recorded_at) }}</span>
        <span>·</span>
        <span>{{ sourceLabel(note.source) }}</span>
        <template v-if="note.space_name">
          <span>·</span>
          <span class="meta-space">
            <Users :size="12" />
            {{ note.space_name }}
          </span>
        </template>
      </div>

      <div class="detail-actions">
        <button
          v-if="!isEditing"
          type="button"
          class="action-icon-btn"
          title="Редактировать заметку"
          aria-label="Редактировать заметку"
          @click="startEditing"
        >
          <Pencil :size="15" />
        </button>

        <button
          v-if="showClose"
          type="button"
          class="action-icon-btn"
          aria-label="Закрыть панель"
          @click="emit('close')"
        >
          <X :size="17" />
        </button>
      </div>
    </header>

    <div
      v-if="note.status !== 'structured' || isBusy"
      class="lifecycle-stepper"
      aria-label="Этапы обработки заметки"
    >
      <div
        v-for="(stage, idx) in lifecycleStages"
        :key="stage.key"
        class="lifecycle-step"
        :class="`lifecycle-step--${stage.state}`"
      >
        <span class="lifecycle-dot" />
        <span class="lifecycle-label">{{ stage.label }}</span>
        <span v-if="idx < lifecycleStages.length - 1" class="lifecycle-arrow">→</span>
      </div>
    </div>

    <div v-if="isBusy" class="processing-banner" role="status">
      <Loader2 :size="16" class="spin-icon" />
      <span>
        {{
          processingStep === 'transcribing'
            ? 'Расшифровываем аудио…'
            : processingStep === 'appending'
              ? 'Дополняем заметку и обновляем структуру…'
              : 'Структурируем заметку через AI…'
        }}
      </span>
    </div>

    <div
      v-else-if="note.status === 'queued' || note.status === 'transcribed'"
      class="diagnostic-banner"
      role="status"
    >
      <div class="diagnostic-text">
        <strong>
          {{
            note.status === 'queued'
              ? 'Заметка ожидает расшифровки на сервере'
              : 'Расшифровка готова, ожидает структурирования AI'
          }}
        </strong>
        <span class="diagnostic-meta">{{ diagnosticSummary }}</span>
        <span v-if="note.error_message" class="diagnostic-err">{{ note.error_message }}</span>
      </div>
      <div class="diagnostic-actions">
        <button
          v-if="!note.id.startsWith('local-') && note.status === 'queued' && note.audio_url"
          type="button"
          class="diagnostic-btn diagnostic-btn--primary"
          @click="emit('transcribe', note.id)"
        >
          <Mic :size="14" />
          <span>Расшифровать сейчас</span>
        </button>
        <button
          v-if="!note.id.startsWith('local-') && note.status === 'transcribed' && note.raw_transcript"
          type="button"
          class="diagnostic-btn diagnostic-btn--primary"
          @click="emit('structure', note.id)"
        >
          <Sparkles :size="14" />
          <span>Обработать AI</span>
        </button>
        <button
          v-if="!note.id.startsWith('local-')"
          type="button"
          class="diagnostic-btn"
          :disabled="refreshingStatus"
          @click="handleRefreshStatus"
        >
          <Loader2 v-if="refreshingStatus" :size="14" class="spin-icon" />
          <RotateCcw v-else :size="14" />
          <span>Обновить</span>
        </button>
      </div>
    </div>

    <template v-if="isEditing">
      <div class="edit-form">
        <label class="edit-field">
          <span class="edit-label">Заголовок</span>
          <input v-model="draftTitle" type="text" class="edit-input" />
        </label>

        <label class="edit-field">
          <span class="edit-label">Выжимка</span>
          <textarea v-model="draftSummary" rows="3" class="edit-textarea" />
        </label>

        <label v-if="spacesStore.spaces.length > 0" class="edit-field">
          <span class="edit-label">Пространство</span>
          <select v-model="draftSpaceId" class="edit-input">
            <option :value="null">Личное</option>
            <option v-for="sp in spacesStore.spaces" :key="sp.id" :value="sp.id">
              {{ sp.name }}
            </option>
          </select>
        </label>

        <div class="edit-field">
          <div class="edit-label-row">
            <span class="edit-label">Срок / событие</span>
            <button
              v-if="draftDueAt"
              type="button"
              class="add-task-btn"
              @click="draftDueAt = ''"
            >
              Очистить
            </button>
          </div>
          <input v-model="draftDueAt" type="datetime-local" class="edit-input" />
        </div>

        <label class="edit-field">
          <span class="edit-label">Теги (через запятую)</span>
          <input
            v-model="draftTagsInput"
            type="text"
            class="edit-input"
            placeholder="работа, идея"
          />
          <div class="edit-quick-tags">
            <button
              v-for="tag in QUICK_TAGS"
              :key="tag"
              type="button"
              class="category-chip"
              :class="{ 'category-chip--active': draftTagsInput.split(',').map((t) => t.trim()).includes(tag) }"
              @click="toggleDraftTag(tag)"
            >
              #{{ tag }}
            </button>
          </div>
        </label>

        <div class="edit-field">
          <div class="edit-label-row">
            <span class="edit-label">Задачи</span>
            <button type="button" class="add-task-btn" @click="addDraftAction">
              <Plus :size="14" />
              <span>Добавить</span>
            </button>
          </div>
          <div v-for="(item, idx) in draftActions" :key="item.id" class="edit-task-row">
            <input v-model="item.text" type="text" class="edit-input" placeholder="Текст задачи" />
            <button
              type="button"
              class="action-icon-btn action-icon-btn--danger"
              title="Удалить задачу"
              @click="removeDraftAction(idx)"
            >
              <X :size="14" />
            </button>
          </div>
        </div>

        <div class="edit-actions">
          <button type="button" class="btn-primary" @click="saveEdits">Сохранить</button>
          <button type="button" class="btn-secondary" @click="cancelEditing">Отмена</button>
        </div>
      </div>
    </template>

    <template v-else>
      <!-- 1b. Заголовок и автор -->
      <div class="detail-head-block">
        <label v-if="isSingleTaskNote" class="single-detail-task">
          <input
            type="checkbox"
            class="task-checkbox single-detail-checkbox"
            :checked="note.action_items[0].done"
            @change="emit('toggleAction', note.id, note.action_items[0].id)"
          />
          <h2 class="detail-title" :class="{ 'task-done': note.action_items[0].done }">
            {{ note.title }}
          </h2>
        </label>
        <h2 v-else class="detail-title">{{ note.title }}</h2>
        <div v-if="note.space_id && (note.created_by_label || note.updated_by_label)" class="collab-meta">
          <span v-if="note.created_by_label">Автор: <strong>{{ note.created_by_label }}</strong></span>
          <span v-if="note.updated_by_label && note.updated_by_label !== note.created_by_label">
            · Изменил: <strong>{{ note.updated_by_label }}</strong>
          </span>
        </div>
      </div>

      <!-- 2. Короткая выжимка, теги и аудиоплеер -->
      <p v-if="note.summary" class="detail-summary">{{ note.summary }}</p>

      <div v-if="note.tags.length > 0 || note.due_at" class="detail-tags">
        <span
          v-if="note.due_at"
          class="due-badge"
          :class="{ 'due-badge--overdue': isDueOverdue(note.due_at) && (totalTasks === 0 || doneTasks < totalTasks) }"
        >
          <Calendar :size="12" />
          <span>{{ formatDueAt(note.due_at) || formatRecordedAt(note.due_at) }}</span>
        </span>
        <span v-for="tag in note.tags" :key="tag" class="tag-pill">#{{ tag }}</span>
      </div>

    </template>

    <div
      v-if="!isEditing && (note.merge_candidate || note.merge_candidate_note_id)"
      class="merge-suggestion-banner"
      role="region"
      aria-label="Предложение объединить заметки"
    >
      <div class="merge-suggestion-head">
        <GitMerge :size="16" />
        <span>
          Найдена похожая заметка:
          <strong>{{ note.merge_candidate?.title || 'Существующая запись' }}</strong>
        </span>
      </div>
      <div class="merge-suggestion-actions">
        <button
          type="button"
          class="merge-btn merge-btn--primary"
          :disabled="mergeBusy || isBusy"
          @click="handleConfirmMerge"
        >
          <Loader2 v-if="mergeBusy" :size="13" class="spin-icon" />
          <span>Объединить</span>
        </button>
        <button
          type="button"
          class="merge-btn"
          :disabled="mergeBusy || isBusy"
          @click="handleDismissMerge"
        >
          Сохранить отдельно
        </button>
        <button
          v-if="note.merge_candidate"
          type="button"
          class="merge-btn merge-btn--ghost"
          @click="showMergeComparison = !showMergeComparison"
        >
          {{ showMergeComparison ? 'Скрыть сравнение' : 'Посмотреть сравнение' }}
        </button>
      </div>

      <div v-if="showMergeComparison && note.merge_candidate" class="merge-compare-grid">
        <div class="merge-compare-card">
          <div class="merge-compare-label">
            Исходная заметка · {{ formatRecordedAt(note.merge_candidate.recorded_at) }}
          </div>
          <div class="merge-compare-title">{{ note.merge_candidate.title }}</div>
          <p v-if="note.merge_candidate.summary" class="merge-compare-text">
            {{ note.merge_candidate.summary }}
          </p>
          <ul v-if="note.merge_candidate.action_items.length > 0" class="merge-compare-tasks">
            <li v-for="item in note.merge_candidate.action_items.slice(0, 4)" :key="item.id">
              {{ item.done ? '☑' : '☐' }} {{ item.text }}
            </li>
          </ul>
        </div>

        <div class="merge-compare-card merge-compare-card--new">
          <div class="merge-compare-label">
            Новая мысль · {{ formatRecordedAt(note.recorded_at) }}
          </div>
          <div class="merge-compare-title">{{ note.title }}</div>
          <p v-if="note.summary" class="merge-compare-text">{{ note.summary }}</p>
          <ul v-if="note.action_items.length > 0" class="merge-compare-tasks">
            <li v-for="item in note.action_items.slice(0, 4)" :key="item.id">
              {{ item.done ? '☑' : '☐' }} {{ item.text }}
            </li>
          </ul>
        </div>
      </div>
    </div>

    <div v-if="unresolvedQuestions.length > 0 && !isEditing" class="ambiguity-banner">
      <div class="ambiguity-header">
        <AlertTriangle :size="15" />
        <span>Стоит перепроверить детали</span>
      </div>
      <ul class="ambiguity-list">
        <li v-for="q in unresolvedQuestions" :key="q.id">{{ q.text }}</li>
      </ul>
    </div>

    <div v-if="note.status === 'failed'" class="error-banner">
      <div class="error-info">
        <AlertTriangle :size="18" />
        <span>{{ note.error_message || 'Не удалось обработать заметку' }}</span>
      </div>
      <div class="error-actions">
        <button
          v-if="note.id.startsWith('local-')"
          type="button"
          class="retry-btn"
          :disabled="isBusy"
          @click="emit('reprocess', note.id)"
        >
          <RotateCcw :size="14" />
          <span>Отправить повторно</span>
        </button>
        <button
          v-if="!note.id.startsWith('local-') && note.audio_url && !isAudioExpired"
          type="button"
          class="retry-btn"
          :disabled="isBusy"
          @click="emit('transcribe', note.id)"
        >
          <Loader2 v-if="processingStep === 'transcribing'" :size="14" class="spin-icon" />
          <Mic v-else :size="14" />
          <span>{{ processingStep === 'transcribing' ? 'Расшифровка…' : 'Расшифровать' }}</span>
        </button>
        <button
          v-if="!note.id.startsWith('local-') && note.raw_transcript"
          type="button"
          class="retry-btn"
          :disabled="isBusy"
          @click="emit('structure', note.id)"
        >
          <Loader2 v-if="processingStep === 'structuring'" :size="14" class="spin-icon" />
          <Sparkles v-else :size="14" />
          <span>{{ processingStep === 'structuring' ? 'Обработка…' : 'Пересобрать AI' }}</span>
        </button>
        <button
          v-if="!note.id.startsWith('local-') && (!note.audio_url || isAudioExpired) && !note.raw_transcript"
          type="button"
          class="retry-btn"
          :disabled="isBusy"
          @click="emit('reprocess', note.id)"
        >
          <RotateCcw :size="14" />
          <span>Повторить</span>
        </button>
      </div>
    </div>

    <div
      v-if="(note.status === 'failed' || note.status === 'transcribed') && note.raw_transcript && !isEditing"
      class="preserved-transcript"
    >
      <div class="preserved-transcript-title">Сохранённая расшифровка</div>
      <p class="transcript-body">{{ note.raw_transcript }}</p>
    </div>

    <div v-if="note.audio_url && !isAudioExpired" class="audio-bar">
      <button
        type="button"
        class="play-btn"
        :aria-label="isPlaying ? 'Пауза' : 'Прослушать оригинал'"
        @click="togglePlayback"
      >
        <Pause v-if="isPlaying" :size="16" />
        <Play v-else :size="16" />
      </button>
      <div class="audio-track">
        <div
          class="audio-progress"
          :style="{ width: `${Math.max(8, audioProgressPct)}%` }"
        />
      </div>
      <span class="audio-duration">{{ formatDuration(note.duration_sec) }}</span>
    </div>

    <!-- 3. Задачи как главный интерактивный элемент -->
    <div v-if="!isEditing && (note.action_items.length > 0 || !note.id.startsWith('local-'))" class="detail-section detail-section--tasks">
      <template v-if="!isSingleTaskNote">
        <div class="section-header-row">
          <div class="tasks-title-wrap">
            <h3 class="section-heading">Задачи</h3>
            <span v-if="totalTasks > 0" class="tasks-counter">
              {{ doneTasks }}/{{ totalTasks }}
            </span>
          </div>
          <button
            v-if="note.action_items.length > 0"
            type="button"
            class="inline-action-btn"
            title="Скопировать список с чекбоксами"
            @click="copyChecklist"
          >
            <Check v-if="copiedListToast" :size="14" />
            <ListChecks v-else :size="14" />
            <span>{{ copiedListToast ? 'Скопировано' : 'Копировать списком' }}</span>
          </button>
        </div>

        <ul v-if="note.action_items.length > 0" class="task-list">
          <li v-for="item in note.action_items" :key="item.id" class="task-row">
            <label class="task-label">
              <input
                type="checkbox"
                class="task-checkbox"
                :checked="item.done"
                @change="emit('toggleAction', note.id, item.id)"
              />
              <span class="task-text-wrap">
                <span :class="{ 'task-done': item.done }">{{ item.text }}</span>
                <span
                  v-if="note.space_id && (item.completed_by_label || item.created_by_label)"
                  class="task-actor"
                >
                  {{ item.done && item.completed_by_label ? `✓ ${item.completed_by_label}` : item.created_by_label }}
                </span>
              </span>
            </label>
          </li>
        </ul>
      </template>

      <form class="add-action-form" @submit.prevent="handleAddQuickAction">
        <input
          v-model="newActionText"
          type="text"
          class="add-action-input"
          :placeholder="isSingleTaskNote ? 'Добавить подзадачу…' : 'Добавить задачу…'"
        />
        <button
          type="submit"
          class="add-action-submit"
          :disabled="!newActionText.trim()"
          title="Добавить пункт"
        >
          <Plus :size="15" />
        </button>
      </form>
    </div>

    <!-- 4. Быстрое дополнение заметки -->
    <div v-if="!isEditing && !note.id.startsWith('local-')" class="append-box">
      <div class="section-header-row">
        <h3 class="section-heading">Дополнить заметку</h3>
        <span v-if="appendRecorder.isRecording.value" class="rec-timer">
          Запись {{ formatDuration(appendRecorder.elapsedSec.value) }}
        </span>
      </div>

      <div v-if="appendRecorder.errorMessage.value" class="append-error">
        {{ appendRecorder.errorMessage.value }}
      </div>

      <div v-if="appendRecorder.isRecording.value" class="append-recording-row">
        <button
          type="button"
          class="append-voice-btn append-voice-btn--stop"
          @click="handleToggleAppendVoice"
        >
          <Square :size="14" />
          <span>Стоп и дополнить</span>
        </button>
        <button
          type="button"
          class="btn-secondary"
          @click="appendRecorder.cancel()"
        >
          Отмена
        </button>
      </div>

      <form v-else class="append-form" @submit.prevent="handleAppendText">
        <input
          v-model="appendText"
          type="text"
          class="append-input"
          :disabled="isBusy"
          placeholder="Дописать текстом или надиктовать…"
        />
        <button
          type="button"
          class="append-voice-btn"
          :disabled="isBusy"
          title="Дополнить голосом"
          @click="handleToggleAppendVoice"
        >
          <Loader2 v-if="isAppending" :size="15" class="spin-icon" />
          <Mic v-else :size="15" />
        </button>
        <button
          type="submit"
          class="append-send-btn"
          :disabled="isBusy || !appendText.trim()"
          title="Отправить дополнение"
        >
          <Loader2 v-if="isAppending" :size="15" class="spin-icon" />
          <Send v-else :size="15" />
        </button>
      </form>
    </div>

    <!-- 4b. Связанные заметки по теме/проекту (хронология) -->
    <div
      v-if="!isEditing && (relatedLoading || relatedNotes.length > 0)"
      class="related-section"
      aria-label="Хронология темы"
    >
      <div class="section-header-row">
        <h3 class="section-heading">
          <GitBranch :size="14" />
          <span>Хронология темы</span>
        </h3>
        <Loader2 v-if="relatedLoading" :size="13" class="spin-icon" />
      </div>

      <div v-if="relatedNotes.length > 0" class="related-timeline">
        <button
          v-for="rel in relatedNotes"
          :key="rel.id"
          type="button"
          class="related-item"
          @click="emit('selectNote', rel.id)"
        >
          <span class="related-dot" />
          <div class="related-content">
            <div class="related-top">
              <span class="related-date">{{ formatRecordedAt(rel.recorded_at) }}</span>
              <span v-if="rel.total_tasks_count > 0" class="related-tasks">
                задач: {{ rel.total_tasks_count - rel.open_tasks_count }}/{{ rel.total_tasks_count }}
              </span>
              <ArrowUpRight :size="13" class="related-arrow" />
            </div>
            <div class="related-title">{{ rel.title }}</div>
            <div v-if="rel.shared_tags.length > 0" class="related-tags">
              <span v-for="tag in rel.shared_tags" :key="tag" class="related-tag">#{{ tag }}</span>
            </div>
          </div>
        </button>
      </div>
    </div>

    <!-- 5. Второстепенные действия и данные: свёрнуты по умолчанию -->
    <div v-if="!isEditing" class="secondary-accordion">
      <button
        type="button"
        class="secondary-toggle"
        :aria-expanded="showSecondary"
        @click="showSecondary = !showSecondary"
      >
        <span class="secondary-toggle-title">
          <SlidersHorizontal :size="14" />
          <span>Дополнительно</span>
        </span>
        <ChevronUp v-if="showSecondary" :size="16" />
        <ChevronDown v-else :size="16" />
      </button>

      <div v-if="showSecondary" class="secondary-body">
        <div class="quick-actions-row">
          <button
            v-if="hasCalendarAction"
            type="button"
            class="quick-action-btn"
            title="Скачать .ics событие для календаря"
            @click="addToCalendar"
          >
            <Check v-if="calendarAddedToast" :size="14" />
            <CalendarPlus v-else :size="14" />
            <span>{{ calendarAddedToast ? 'Событие создано' : 'В календарь (.ics)' }}</span>
          </button>

          <button
            type="button"
            class="quick-action-btn quick-action-btn--subtle"
            title="Скопировать заметку в формате Markdown"
            @click="copyMarkdown"
          >
            <Check v-if="copiedMdToast" :size="14" />
            <Copy v-else :size="14" />
            <span>{{ copiedMdToast ? 'Скопировано' : 'Копировать Markdown' }}</span>
          </button>

          <button
            type="button"
            class="quick-action-btn quick-action-btn--subtle"
            @click="downloadMarkdown"
          >
            <Download :size="14" />
            <span>Скачать .md</span>
          </button>
        </div>

        <div v-if="note.raw_transcript" class="secondary-subsection">
          <button
            type="button"
            class="sub-toggle"
            @click="showTranscript = !showTranscript"
          >
            <span>Исходная расшифровка</span>
            <ChevronUp v-if="showTranscript" :size="15" />
            <ChevronDown v-else :size="15" />
          </button>
          <p v-if="showTranscript" class="transcript-body">
            {{ note.raw_transcript }}
          </p>
        </div>

        <div v-if="note.space_id && !note.id.startsWith('local-')" class="secondary-subsection">
          <button
            type="button"
            class="sub-toggle"
            @click="toggleActivity"
          >
            <span class="activity-title">
              <History :size="14" />
              <span>История изменений</span>
            </span>
            <ChevronUp v-if="showActivity" :size="15" />
            <ChevronDown v-else :size="15" />
          </button>

          <div v-if="showActivity" class="activity-list">
            <div v-if="activityLoading" class="activity-empty">
              <Loader2 :size="14" class="spin-icon" />
              <span>Загружаем историю…</span>
            </div>
            <div v-else-if="activityItems.length === 0" class="activity-empty">
              Пока нет записей в истории.
            </div>
            <div v-for="act in activityItems" :key="act.id" class="activity-row">
              <span class="activity-actor">{{ act.user_label }}</span>
              <span class="activity-action">{{ activityLabel(act.action) }}</span>
              <span v-if="act.details" class="activity-details">· {{ act.details }}</span>
              <span class="activity-time">{{ formatRecordedAt(act.created_at) }}</span>
            </div>
          </div>
        </div>

        <div class="service-actions-row">
          <button
            type="button"
            class="service-btn"
            @click="setNoteKind(activeKind === 'task' ? 'idea' : 'task')"
          >
            <Lightbulb v-if="activeKind === 'task'" :size="14" />
            <CheckSquare v-else :size="14" />
            <span>{{ activeKind === 'task' ? 'Сделать Идеей' : 'Перенести в Дела' }}</span>
          </button>

          <button
            v-if="note.audio_url || note.duration_sec !== null"
            type="button"
            class="service-btn"
            :disabled="isBusy || isAudioExpired"
            :title="isAudioExpired ? 'Аудиозапись хранится 7 дней и уже удалена с сервера' : undefined"
            @click="emit('transcribe', note.id)"
          >
            <Loader2 v-if="processingStep === 'transcribing'" :size="14" class="spin-icon" />
            <Mic v-else :size="14" />
            <span>
              {{
                processingStep === 'transcribing'
                  ? 'Расшифровка…'
                  : isAudioExpired
                    ? 'Аудио устарело'
                    : 'Расшифровать заново'
              }}
            </span>
          </button>

          <button
            v-if="note.raw_transcript"
            type="button"
            class="service-btn"
            :disabled="isBusy"
            @click="emit('structure', note.id)"
          >
            <Loader2 v-if="processingStep === 'structuring'" :size="14" class="spin-icon" />
            <Sparkles v-else :size="14" />
            <span>{{ processingStep === 'structuring' ? 'Обработка AI…' : 'Пересобрать AI' }}</span>
          </button>

          <button
            v-if="!note.id.startsWith('local-') && notesStore.sortedNotes.length > 1"
            type="button"
            class="service-btn"
            :disabled="isBusy || mergeBusy"
            @click="toggleManualMerge"
          >
            <GitMerge :size="14" />
            <span>{{ showManualMerge ? 'Скрыть слияние' : 'Объединить с другой' }}</span>
          </button>

          <button
            type="button"
            class="service-btn service-btn--danger"
            @click="requestDelete"
          >
            <Trash2 :size="14" />
            <span>{{ confirmDelete ? 'Точно удалить?' : 'Удалить заметку' }}</span>
          </button>
        </div>
        <div v-if="showManualMerge" class="manual-merge-box">
          <input
            v-model="manualMergeQuery"
            type="search"
            class="manual-merge-search"
            placeholder="Найти заметку для объединения…"
          />
          <div v-if="manualMergeCandidates.length === 0" class="manual-merge-empty">
            Подходящих заметок не найдено.
          </div>
          <div v-else class="manual-merge-list">
            <button
              v-for="cand in manualMergeCandidates"
              :key="cand.id"
              type="button"
              class="manual-merge-item"
              :class="{ 'manual-merge-item--selected': selectedMergeTargetId === cand.id }"
              @click="selectedMergeTargetId = cand.id"
            >
              <span class="manual-merge-item-title">{{ cand.title }}</span>
              <span class="manual-merge-item-meta">
                {{ formatRecordedAt(cand.recorded_at) }}
                <template v-if="cand.tags.length > 0">
                  · #{{ cand.tags.slice(0, 3).join(' #') }}
                </template>
              </span>
            </button>
          </div>
          <div v-if="selectedMergeTarget" class="manual-merge-confirm">
            <span class="manual-merge-confirm-text">
              Текущая заметка будет добавлена в «<strong>{{ selectedMergeTarget.title }}</strong>» и удалена.
            </span>
            <div class="manual-merge-confirm-actions">
              <button
                type="button"
                class="merge-btn merge-btn--primary"
                :disabled="mergeBusy || isBusy"
                @click="handleManualMerge"
              >
                <Loader2 v-if="mergeBusy" :size="13" class="spin-icon" />
                <span>Объединить</span>
              </button>
              <button
                type="button"
                class="merge-btn"
                :disabled="mergeBusy"
                @click="toggleManualMerge"
              >
                Отмена
              </button>
            </div>
          </div>
        </div>
        <p v-if="isAudioExpired && (note.audio_url || note.duration_sec !== null)" class="audio-expired-hint">
          Аудиозапись хранится на сервере 7 дней и уже удалена для экономии места — расшифровка заново недоступна, но заметку можно пересобрать из текста.
        </p>
      </div>
    </div>
  </section>
</template>

<style scoped>
.detail-panel {
  padding: 20px;
  border-radius: var(--radius-lg);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.detail-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.detail-header--sticky {
  position: sticky;
  top: 0;
  z-index: 5;
  margin: -20px -20px 0;
  padding: 14px 20px 10px;
  background: var(--bg-surface);
  border-bottom: 1px solid var(--border-subtle);
  border-top-left-radius: var(--radius-lg);
  border-top-right-radius: var(--radius-lg);
}

.detail-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  font-size: 0.78rem;
  color: var(--text-muted);
}

.status-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border-radius: var(--radius-full);
  font-size: 0.72rem;
  font-weight: 600;
}

.tone-success {
  color: var(--status-success);
  background: var(--status-success-soft);
}

.tone-warning {
  color: var(--status-warning);
  background: var(--status-warning-soft);
}

.tone-danger {
  color: var(--status-danger);
  background: var(--status-danger-soft);
}

.tone-info {
  color: var(--accent-primary-text);
  background: var(--accent-primary-soft);
}

.tone-muted {
  color: var(--text-secondary);
  background: var(--bg-surface-muted);
}

.meta-space {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--accent-primary-text);
  font-weight: 600;
}

.processing-banner {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  border-radius: var(--radius-md);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-size: 0.85rem;
  font-weight: 600;
}

.diagnostic-banner {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px;
  border-radius: var(--radius-md);
  background: var(--status-warning-soft);
  border: 1px solid color-mix(in srgb, var(--status-warning) 30%, transparent);
}

.diagnostic-text {
  display: flex;
  flex-direction: column;
  gap: 3px;
  font-size: 0.85rem;
  color: var(--text-primary);
}

.diagnostic-meta {
  font-family: var(--font-mono);
  font-size: 0.74rem;
  color: var(--text-secondary);
}

.diagnostic-err {
  font-size: 0.78rem;
  color: var(--status-danger);
}

.diagnostic-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.diagnostic-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 11px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-primary);
  font-size: 0.8rem;
  font-weight: 600;
}

.diagnostic-btn--primary {
  border-color: var(--accent-primary);
  background: var(--accent-primary);
  color: var(--text-on-accent);
}

.detail-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.action-icon-btn {
  width: 32px;
  height: 32px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  display: grid;
  place-items: center;
}

.action-icon-btn:hover {
  background: var(--bg-surface-hover);
  color: var(--text-primary);
}

.action-icon-btn--danger:hover {
  color: var(--status-danger);
  border-color: var(--status-danger);
}

.detail-head-block {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.single-detail-task {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  cursor: pointer;
}

.single-detail-checkbox {
  margin-top: 5px;
  width: 19px;
  height: 19px;
  flex-shrink: 0;
}

.detail-title {
  margin: 0;
  font-size: 1.25rem;
  line-height: 1.25;
  letter-spacing: -0.015em;
}

.detail-summary {
  margin: 0;
  color: var(--text-secondary);
  font-size: 0.94rem;
  line-height: 1.48;
}

.collab-meta {
  font-size: 0.78rem;
  color: var(--text-muted);
}

.detail-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.due-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 9px;
  border-radius: var(--radius-full);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-size: 0.78rem;
  font-weight: 600;
  white-space: nowrap;
}

.due-badge--overdue {
  background: var(--status-danger-soft);
  color: var(--status-danger);
}

.tag-pill {
  padding: 2px 9px;
  border-radius: var(--radius-full);
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
  font-size: 0.78rem;
}

.kind-switcher {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.kind-switch-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 10px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 0.78rem;
  font-weight: 500;
  white-space: nowrap;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.kind-switch-btn:hover {
  border-color: var(--border-strong);
  background: var(--bg-surface-hover);
}

.kind-switch-btn--active.kind-switch-btn--task {
  border-color: var(--accent-primary);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-weight: 600;
}

.kind-switch-btn--active.kind-switch-btn--idea {
  border-color: var(--status-warning);
  background: var(--status-warning-soft);
  color: var(--status-warning);
  font-weight: 600;
}

.kind-switch-btn--active.kind-switch-btn--event {
  border-color: #7c3aed;
  background: rgba(124, 58, 237, 0.12);
  color: #6d28d9;
  font-weight: 600;
}

.kind-switch-btn--active.kind-switch-btn--note {
  border-color: var(--border-strong);
  background: var(--bg-surface-muted);
  color: var(--text-primary);
  font-weight: 600;
}

.edit-quick-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 4px;
}

.category-chip {
  padding: 3px 9px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: transparent;
  color: var(--text-secondary);
  font-size: 0.78rem;
}

.category-chip--active {
  border-color: var(--accent-primary);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-weight: 600;
}

.edit-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.edit-field {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.edit-label-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.edit-label {
  font-size: 0.78rem;
  font-weight: 600;
  color: var(--text-muted);
  text-transform: uppercase;
  letter-spacing: 0.03em;
}

.edit-input,
.edit-textarea {
  width: 100%;
  padding: 8px 10px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-strong);
  background: var(--bg-surface);
  font-size: 0.9rem;
}

.edit-task-row {
  display: flex;
  align-items: center;
  gap: 6px;
}

.add-task-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 8px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface-muted);
  font-size: 0.78rem;
}

.edit-actions {
  display: flex;
  gap: 8px;
}

.btn-primary {
  padding: 8px 14px;
  border-radius: var(--radius-sm);
  border: none;
  background: var(--accent-primary);
  color: var(--text-on-accent);
  font-size: 0.875rem;
  font-weight: 600;
}

.btn-secondary {
  padding: 8px 14px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 0.875rem;
}

.error-banner {
  padding: 12px;
  border-radius: var(--radius-md);
  background: var(--status-danger-soft);
  color: var(--status-danger);
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  font-size: 0.875rem;
}

.error-info {
  display: flex;
  align-items: center;
  gap: 8px;
}

.error-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.retry-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  border-radius: var(--radius-sm);
  border: none;
  background: var(--status-danger);
  color: #fff;
  font-size: 0.8rem;
  font-weight: 600;
}

.retry-btn:disabled {
  opacity: 0.65;
  cursor: wait;
}

.spin-icon {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

.audio-bar {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 12px;
  border-radius: var(--radius-md);
  background: var(--bg-surface-muted);
}

.play-btn {
  width: 34px;
  height: 34px;
  border-radius: var(--radius-full);
  border: none;
  background: var(--text-primary);
  color: var(--bg-canvas);
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

.audio-track {
  flex: 1;
  height: 6px;
  border-radius: var(--radius-full);
  background: var(--border-strong);
  overflow: hidden;
}

.audio-progress {
  width: 28%;
  height: 100%;
  border-radius: var(--radius-full);
  background: var(--accent-primary);
  transition: width 0.4s ease;
}

.audio-duration {
  font-family: var(--font-mono);
  font-size: 0.8rem;
  color: var(--text-secondary);
}

.detail-section {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.detail-section--tasks {
  padding: 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
}

.section-header-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.tasks-title-wrap {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.tasks-counter {
  padding: 1px 8px;
  border-radius: var(--radius-full);
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
  font-size: 0.76rem;
  font-weight: 600;
}

.section-heading {
  margin: 0;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 0.84rem;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--text-muted);
}

.inline-action-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 10px;
  border-radius: var(--radius-full);
  border: 1px solid color-mix(in srgb, var(--accent-primary) 35%, transparent);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-size: 0.76rem;
  font-weight: 600;
}

.task-list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.task-label {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  cursor: pointer;
  font-size: 0.94rem;
}

.task-checkbox {
  margin-top: 3px;
  accent-color: var(--status-success);
  width: 16px;
  height: 16px;
}

.task-text-wrap {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 6px;
}

.task-actor {
  font-size: 0.74rem;
  color: var(--text-muted);
}

.task-done {
  text-decoration: line-through;
  color: var(--text-muted);
}

.add-action-form {
  display: flex;
  gap: 6px;
  margin-top: 2px;
}

.add-action-input {
  flex: 1;
  padding: 7px 10px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  font-size: 0.86rem;
}

.add-action-submit {
  width: 34px;
  height: 34px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface-muted);
  color: var(--text-primary);
  display: grid;
  place-items: center;
}

.add-action-submit:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.append-box {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px;
  border-radius: var(--radius-md);
  background: var(--bg-surface-muted);
}

.rec-timer {
  font-family: var(--font-mono);
  font-size: 0.8rem;
  font-weight: 600;
  color: var(--accent-record);
}

.append-error {
  font-size: 0.8rem;
  color: var(--status-danger);
}

.append-form,
.append-recording-row {
  display: flex;
  align-items: center;
  gap: 6px;
}

.append-input {
  flex: 1;
  min-width: 0;
  padding: 8px 10px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  font-size: 0.88rem;
}

.append-voice-btn,
.append-send-btn {
  height: 36px;
  padding: 0 11px;
  border-radius: var(--radius-sm);
  border: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  font-size: 0.84rem;
  font-weight: 600;
}

.append-voice-btn {
  background: var(--accent-record);
  color: #fff;
}

.append-voice-btn--stop {
  flex: 1;
}

.append-send-btn {
  background: var(--accent-primary);
  color: var(--text-on-accent);
}

.append-voice-btn:disabled,
.append-send-btn:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.related-section {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-top: 4px;
}

.related-timeline {
  display: flex;
  flex-direction: column;
  gap: 6px;
  border-left: 2px solid var(--border-subtle);
  margin-left: 6px;
  padding-left: 12px;
}

.related-item {
  position: relative;
  text-align: left;
  padding: 8px 10px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface-muted);
  display: flex;
  align-items: flex-start;
  gap: 8px;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.related-item:hover {
  border-color: var(--accent-primary);
  background: var(--bg-surface-hover);
}

.related-dot {
  position: absolute;
  left: -17px;
  top: 14px;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--accent-primary);
  border: 2px solid var(--bg-surface);
}

.related-content {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.related-top {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.72rem;
  color: var(--text-muted);
}

.related-tasks {
  padding: 1px 6px;
  border-radius: var(--radius-full);
  background: var(--bg-surface);
  color: var(--text-secondary);
}

.related-arrow {
  margin-left: auto;
  flex-shrink: 0;
}

.related-title {
  font-size: 0.84rem;
  font-weight: 600;
  color: var(--text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.related-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.related-tag {
  font-size: 0.72rem;
  color: var(--accent-primary-text);
}

.secondary-accordion {
  border-top: 1px solid var(--border-subtle);
  padding-top: 4px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.secondary-toggle {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 0;
  border: none;
  background: transparent;
  color: var(--text-secondary);
  font-size: 0.86rem;
  font-weight: 600;
}

.secondary-toggle-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.secondary-toggle-hint {
  font-weight: 400;
  font-size: 0.78rem;
  color: var(--text-muted);
}

.secondary-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding-bottom: 4px;
}

.quick-actions-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.quick-action-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 11px;
  border-radius: var(--radius-sm);
  border: 1px solid color-mix(in srgb, var(--accent-primary) 35%, transparent);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-size: 0.82rem;
  font-weight: 600;
}

.quick-action-btn--subtle {
  border-color: var(--border-subtle);
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
  font-weight: 500;
}

.quick-action-btn--subtle:hover {
  background: var(--bg-surface-hover);
  color: var(--text-primary);
}

.secondary-subsection {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.sub-toggle {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 6px 8px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  color: var(--text-secondary);
  font-size: 0.83rem;
  font-weight: 600;
}

.transcript-body {
  margin: 0;
  padding: 10px 12px;
  border-radius: var(--radius-md);
  background: var(--bg-surface-muted);
  font-size: 0.86rem;
  color: var(--text-secondary);
  line-height: 1.55;
}

.activity-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.activity-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px 12px;
  border-radius: var(--radius-md);
  background: var(--bg-surface-muted);
  font-size: 0.8rem;
}

.activity-empty {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--text-muted);
}

.activity-row {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  line-height: 1.4;
}

.activity-actor {
  font-weight: 600;
  color: var(--text-primary);
}

.activity-action {
  color: var(--text-secondary);
}

.activity-details {
  color: var(--text-muted);
}

.activity-time {
  margin-left: auto;
  color: var(--text-muted);
  font-size: 0.74rem;
}

.service-actions-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  padding-top: 4px;
  border-top: 1px solid var(--border-subtle);
}

.service-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 10px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-subtle);
  background: transparent;
  color: var(--text-secondary);
  font-size: 0.8rem;
  font-weight: 500;
}

.service-btn:hover:not(:disabled) {
  background: var(--bg-surface-hover);
  color: var(--text-primary);
}

.service-btn:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.audio-expired-hint {
  margin: 0;
  font-size: 0.76rem;
  line-height: 1.4;
  color: var(--text-muted);
}

.manual-merge-box {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface-muted);
}

.manual-merge-search {
  width: 100%;
  padding: 7px 10px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  font-size: 0.84rem;
}

.manual-merge-empty {
  font-size: 0.8rem;
  color: var(--text-muted);
  padding: 4px 2px;
}

.manual-merge-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  max-height: 200px;
  overflow-y: auto;
}

.manual-merge-item {
  text-align: left;
  padding: 7px 10px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.manual-merge-item:hover {
  border-color: var(--accent-primary);
}

.manual-merge-item--selected {
  border-color: var(--accent-primary);
  background: var(--accent-primary-soft);
}

.manual-merge-item-title {
  font-size: 0.84rem;
  font-weight: 600;
  color: var(--text-primary);
}

.manual-merge-item-meta {
  font-size: 0.74rem;
  color: var(--text-muted);
}

.manual-merge-confirm {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-top: 6px;
  border-top: 1px solid var(--border-subtle);
}

.manual-merge-confirm-text {
  font-size: 0.8rem;
  color: var(--text-secondary);
  line-height: 1.35;
}

.manual-merge-confirm-actions {
  display: flex;
  gap: 6px;
}

.service-btn--danger {
  margin-left: auto;
  color: var(--status-danger);
  border-color: color-mix(in srgb, var(--status-danger) 30%, transparent);
}

.service-btn--danger:hover {
  background: var(--status-danger-soft);
  color: var(--status-danger);
}

.lifecycle-stepper {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  padding: 8px 10px;
  border-radius: var(--radius-md);
  background: var(--bg-surface-muted);
  font-size: 0.75rem;
}

.lifecycle-step {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: var(--text-muted);
}

.lifecycle-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--border-strong);
}

.lifecycle-step--done {
  color: var(--status-success);
}

.lifecycle-step--done .lifecycle-dot {
  background: var(--status-success);
}

.lifecycle-step--active {
  color: var(--accent-primary-text);
  font-weight: 600;
}

.lifecycle-step--active .lifecycle-dot {
  background: var(--accent-primary);
}

.lifecycle-step--error {
  color: var(--status-danger);
  font-weight: 600;
}

.lifecycle-step--error .lifecycle-dot {
  background: var(--status-danger);
}

.lifecycle-arrow {
  opacity: 0.45;
}

.merge-suggestion-banner {
  padding: 12px;
  border-radius: var(--radius-md);
  border: 1px solid color-mix(in srgb, var(--status-warning) 35%, transparent);
  background: var(--status-warning-soft);
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.merge-suggestion-head {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  font-size: 0.86rem;
  color: var(--text-primary);
  line-height: 1.35;
}

.merge-suggestion-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.merge-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 6px 11px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-primary);
  font-size: 0.8rem;
  font-weight: 500;
  white-space: nowrap;
}

.merge-btn--primary {
  border-color: var(--accent-primary);
  background: var(--accent-primary);
  color: var(--text-on-accent);
  font-weight: 600;
}

.merge-btn--ghost {
  background: transparent;
}

.merge-btn:disabled {
  opacity: 0.55;
  cursor: wait;
}

.merge-compare-grid {
  display: grid;
  grid-template-columns: 1fr;
  gap: 8px;
}

@media (min-width: 640px) {
  .merge-compare-grid {
    grid-template-columns: 1fr 1fr;
  }
}

.merge-compare-card {
  padding: 10px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.merge-compare-card--new {
  border-color: color-mix(in srgb, var(--accent-primary) 40%, transparent);
}

.merge-compare-label {
  font-size: 0.72rem;
  font-weight: 600;
  color: var(--text-muted);
}

.merge-compare-title {
  font-size: 0.88rem;
  font-weight: 600;
  color: var(--text-primary);
}

.merge-compare-text {
  margin: 0;
  font-size: 0.8rem;
  color: var(--text-secondary);
  line-height: 1.4;
}

.merge-compare-tasks {
  margin: 0;
  padding-left: 0;
  list-style: none;
  font-size: 0.78rem;
  color: var(--text-secondary);
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.ambiguity-banner {
  padding: 10px 12px;
  border-radius: var(--radius-md);
  background: var(--status-warning-soft);
  color: var(--status-warning);
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 0.85rem;
}

.ambiguity-header {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
}

.ambiguity-list {
  margin: 0;
  padding-left: 18px;
}

.preserved-transcript {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.preserved-transcript-title {
  font-size: 0.78rem;
  font-weight: 600;
  color: var(--text-muted);
  text-transform: uppercase;
  letter-spacing: 0.03em;
}
</style>
