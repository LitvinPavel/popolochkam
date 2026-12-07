<script setup lang="ts">
import { computed, onUnmounted, ref, shallowRef, watch } from 'vue'
import {
  AlertTriangle,
  CalendarPlus,
  Check,
  ChevronDown,
  ChevronUp,
  Copy,
  Download,
  History,
  ListChecks,
  Loader2,
  Mic,
  MoreHorizontal,
  Pause,
  Pencil,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  Send,
  Sparkles,
  Square,
  Trash2,
  Users,
  X
} from 'lucide-vue-next'
import { useRecorder } from '@/composables/useRecorder'
import { QUICK_TAGS } from '@/data/mockNotes'
import type { RecordedAudio } from '@/services/audio/RecorderService'
import type { NotePatchPayload } from '@/services/sync/ApiSyncTransport'
import type { NoteProcessingStep } from '@/stores/notesStore'
import type { ActionItem, Note, NoteActivityItem, Space } from '@/types/note'
import {
  downloadNoteIcs,
  formatDuration,
  formatRecordedAt,
  noteListToClipboardText,
  noteToMarkdown,
  sourceLabel,
  statusLabel
} from '@/utils/formatters'

interface Props {
  note: Note
  spaces?: Space[]
  showClose?: boolean
  processingStep?: NoteProcessingStep | null
  resolveAudio?: (note: Note) => Promise<string | null>
  loadActivity?: ((noteId: string) => Promise<NoteActivityItem[]>) | null
}

interface Emits {
  close: []
  toggleAction: [noteId: string, itemId: string]
  addAction: [noteId: string, text: string]
  appendNote: [noteId: string, payload: { text?: string; audio?: RecordedAudio }]
  refreshNote: [noteId: string]
  updateNote: [noteId: string, patch: NotePatchPayload]
  transcribe: [noteId: string]
  structure: [noteId: string, tags?: string[]]
  reprocess: [noteId: string, tags?: string[]]
  delete: [noteId: string]
}

const props = withDefaults(defineProps<Props>(), {
  spaces: () => [],
  showClose: false,
  processingStep: null,
  resolveAudio: undefined,
  loadActivity: null
})
const emit = defineEmits<Emits>()

const appendRecorder = useRecorder()

const showTranscript = shallowRef(
  props.note.status === 'transcribed' || props.note.status === 'failed'
)
const isPlaying = shallowRef(false)
const audioProgressPct = shallowRef(0)
const copiedListToast = shallowRef(false)
const copiedMdToast = shallowRef(false)
const calendarAddedToast = shallowRef(false)
const menuOpen = shallowRef(false)
const confirmDelete = shallowRef(false)
const refreshing = shallowRef(false)

const newActionText = shallowRef('')
const appendText = shallowRef('')
const appending = shallowRef(false)
const appendError = shallowRef('')

const showActivity = shallowRef(false)
const loadingActivity = shallowRef(false)
const activityItems = ref<NoteActivityItem[]>([])

const isEditing = shallowRef(false)
const draftTitle = shallowRef('')
const draftSummary = shallowRef('')
const draftTagsInput = shallowRef('')
const draftSpaceId = shallowRef<string | null>(null)
const draftActions = ref<ActionItem[]>([])

let audioEl: HTMLAudioElement | null = null
let activeObjectUrl: string | null = null
let deleteConfirmTimer: ReturnType<typeof setTimeout> | null = null

const isBusy = computed(() => Boolean(props.processingStep))

const activeStatusText = computed(() => {
  if (props.processingStep === 'transcribing') return 'Расшифровка…'
  if (props.processingStep === 'structuring') return 'Обработка AI…'
  return statusLabel(props.note.status)
})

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
  menuOpen.value = false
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

watch(
  () => props.note.id,
  () => {
    resetAudioPlayer()
    clearDeleteConfirm()
    menuOpen.value = false
    showTranscript.value =
      props.note.status === 'transcribed' || props.note.status === 'failed'
    isEditing.value = false
    newActionText.value = ''
    appendText.value = ''
    appendError.value = ''
    showActivity.value = false
    activityItems.value = []
    if (appendRecorder.isRecording.value) {
      appendRecorder.cancel()
    }
  }
)

watch(
  () => props.note.status,
  (nextStatus) => {
    if (nextStatus === 'transcribed' || nextStatus === 'failed') {
      showTranscript.value = true
    }
  }
)

onUnmounted(() => {
  resetAudioPlayer()
  clearDeleteConfirm()
  if (appendRecorder.isRecording.value) {
    appendRecorder.cancel()
  }
})

function startEditing() {
  menuOpen.value = false
  draftTitle.value = props.note.title
  draftSummary.value = props.note.summary
  draftTagsInput.value = props.note.tags.join(', ')
  draftSpaceId.value = props.note.space_id ?? null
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
    ...(props.spaces.length > 0 ? { space_id: draftSpaceId.value } : {})
  })
  isEditing.value = false
}

function submitNewAction() {
  const text = newActionText.value.trim()
  if (!text) return
  emit('addAction', props.note.id, text)
  newActionText.value = ''
}

async function handleRefreshNote() {
  if (refreshing.value) return
  refreshing.value = true
  try {
    emit('refreshNote', props.note.id)
    if (showActivity.value && props.loadActivity) {
      activityItems.value = await props.loadActivity(props.note.id)
    }
  } finally {
    setTimeout(() => {
      refreshing.value = false
    }, 450)
  }
}

async function submitAppendText() {
  const text = appendText.value.trim()
  if (!text || appending.value) return
  appending.value = true
  appendError.value = ''
  try {
    emit('appendNote', props.note.id, { text })
    appendText.value = ''
  } catch (err) {
    appendError.value = err instanceof Error ? err.message : 'Не удалось дополнить заметку'
  } finally {
    appending.value = false
  }
}

async function toggleAppendRecord() {
  if (!appendRecorder.isRecording.value) {
    appendError.value = ''
    await appendRecorder.start()
    return
  }
  const audio = await appendRecorder.stop()
  if (!audio) return
  appending.value = true
  try {
    emit('appendNote', props.note.id, { audio })
  } finally {
    appending.value = false
  }
}

async function toggleActivity() {
  showActivity.value = !showActivity.value
  if (showActivity.value && props.loadActivity && activityItems.value.length === 0) {
    loadingActivity.value = true
    try {
      activityItems.value = await props.loadActivity(props.note.id)
    } finally {
      loadingActivity.value = false
    }
  }
}

function activityActionLabel(action: string): string {
  const map: Record<string, string> = {
    created: 'создал(а) заметку',
    edited: 'изменил(а) заметку',
    append: 'дополнил(а) заметку',
    action_added: 'добавил(а) задачу',
    action_completed: 'выполнил(а) задачу',
    action_reopened: 'вернул(а) задачу в работу'
  }
  return map[action] ?? action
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

function handleMenuTranscribe() {
  menuOpen.value = false
  emit('transcribe', props.note.id)
}

function handleMenuStructure() {
  menuOpen.value = false
  emit('structure', props.note.id)
}

function handleMenuDownload() {
  menuOpen.value = false
  downloadMarkdown()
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
    <header class="detail-header">
      <div class="detail-meta">
        <span>{{ formatRecordedAt(note.recorded_at) }}</span>
        <span>·</span>
        <span>{{ sourceLabel(note.source) }}</span>
        <template v-if="note.space_name">
          <span>·</span>
          <span class="space-badge">
            <Users :size="11" />
            {{ note.space_name }}
          </span>
        </template>
        <template v-if="note.space_id && note.created_by_label">
          <span>·</span>
          <span>от {{ note.created_by_label }}</span>
        </template>
        <span>·</span>
        <span class="status-text" :class="{ 'status-text--busy': isBusy }">
          {{ activeStatusText }}
        </span>
      </div>

      <div class="detail-actions">
        <button
          v-if="!isEditing && !note.id.startsWith('local-')"
          type="button"
          class="action-icon-btn"
          title="Обновить заметку с сервера"
          aria-label="Обновить заметку"
          @click="handleRefreshNote"
        >
          <RefreshCw :size="15" :class="{ 'spin-icon': refreshing }" />
        </button>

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

        <div class="menu-wrap">
          <button
            type="button"
            class="action-icon-btn"
            title="Действия"
            aria-label="Дополнительные действия"
            :aria-expanded="menuOpen"
            @click="menuOpen = !menuOpen"
          >
            <MoreHorizontal :size="16" />
          </button>

          <div v-if="menuOpen" class="actions-menu" role="menu">
            <button
              v-if="note.audio_url"
              type="button"
              class="menu-item"
              :disabled="isBusy"
              @click="handleMenuTranscribe"
            >
              <Loader2 v-if="processingStep === 'transcribing'" :size="14" class="spin-icon" />
              <Mic v-else :size="14" />
              <span>{{ processingStep === 'transcribing' ? 'Расшифровка…' : 'Расшифровать заново' }}</span>
            </button>
            <button
              v-if="note.raw_transcript"
              type="button"
              class="menu-item"
              :disabled="isBusy"
              @click="handleMenuStructure"
            >
              <Loader2 v-if="processingStep === 'structuring'" :size="14" class="spin-icon" />
              <Sparkles v-else :size="14" />
              <span>{{ processingStep === 'structuring' ? 'Обработка AI…' : 'Пересобрать через AI' }}</span>
            </button>
            <button type="button" class="menu-item" @click="handleMenuDownload">
              <Download :size="14" />
              <span>Скачать Markdown (.md)</span>
            </button>
            <div class="menu-divider" />
            <button
              type="button"
              class="menu-item menu-item--danger"
              @click="requestDelete"
            >
              <Trash2 :size="14" />
              <span>{{ confirmDelete ? 'Точно удалить?' : 'Удалить заметку' }}</span>
            </button>
          </div>
        </div>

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

        <label v-if="spaces.length > 0" class="edit-field">
          <span class="edit-label">Пространство</span>
          <select v-model="draftSpaceId" class="edit-input">
            <option :value="null">Личная заметка</option>
            <option v-for="space in spaces" :key="space.id" :value="space.id">
              {{ space.name }}
            </option>
          </select>
        </label>

        <div class="edit-actions">
          <button type="button" class="btn-primary" @click="saveEdits">Сохранить</button>
          <button type="button" class="btn-secondary" @click="cancelEditing">Отмена</button>
        </div>
      </div>
    </template>

    <template v-else>
      <h2 class="detail-title">{{ note.title }}</h2>
      <p v-if="note.summary" class="detail-summary">{{ note.summary }}</p>

      <div v-if="note.tags.length > 0" class="detail-tags">
        <span v-for="tag in note.tags" :key="tag" class="tag-pill">#{{ tag }}</span>
      </div>
    </template>

    <div v-if="note.status === 'failed'" class="error-banner">
      <div class="error-info">
        <AlertTriangle :size="18" />
        <span>{{ note.error_message || 'Не удалось обработать заметку' }}</span>
      </div>
      <div class="error-actions">
        <button
          v-if="note.audio_url"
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
          v-if="note.raw_transcript"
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
          v-if="!note.audio_url && !note.raw_transcript"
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

    <div v-if="note.audio_url" class="audio-bar">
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

    <div v-if="!isEditing && (note.action_items.length > 0 || note.space_id)" class="detail-section">
      <div class="section-header-row">
        <h3 class="section-heading">Задачи</h3>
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

      <form class="quick-add-task" @submit.prevent="submitNewAction">
        <input
          v-model="newActionText"
          type="text"
          class="quick-add-input"
          placeholder="Добавить пункт в список…"
          maxlength="500"
        />
        <button
          type="submit"
          class="quick-add-btn"
          :disabled="!newActionText.trim()"
          title="Добавить пункт"
        >
          <Plus :size="15" />
        </button>
      </form>
    </div>

    <div v-if="!isEditing && !note.id.startsWith('local-')" class="append-box">
      <form class="append-row" @submit.prevent="submitAppendText">
        <input
          v-model="appendText"
          type="text"
          class="quick-add-input"
          placeholder="Дополнить заметку текстом или голосом…"
          :disabled="appending || appendRecorder.isRecording.value"
        />
        <button
          type="button"
          class="append-mic-btn"
          :class="{ 'append-mic-btn--recording': appendRecorder.isRecording.value }"
          :disabled="appending"
          :title="appendRecorder.isRecording.value ? 'Остановить и добавить' : 'Надиктовать дополнение'"
          @click="toggleAppendRecord"
        >
          <Square v-if="appendRecorder.isRecording.value" :size="14" />
          <Mic v-else :size="15" />
        </button>
        <button
          type="submit"
          class="quick-add-btn"
          :disabled="appending || appendRecorder.isRecording.value || !appendText.trim()"
          title="Дополнить"
        >
          <Loader2 v-if="appending" :size="14" class="spin-icon" />
          <Send v-else :size="14" />
        </button>
      </form>
      <p v-if="appendError || appendRecorder.errorMessage.value" class="append-error">
        {{ appendError || appendRecorder.errorMessage.value }}
      </p>
    </div>

    <div v-if="!isEditing" class="quick-actions-row">
      <button
        v-if="hasCalendarAction"
        type="button"
        class="quick-action-btn"
        title="Скачать .ics событие для календаря"
        @click="addToCalendar"
      >
        <Check v-if="calendarAddedToast" :size="15" />
        <CalendarPlus v-else :size="15" />
        <span>{{ calendarAddedToast ? 'Событие создано' : 'Добавить в календарь' }}</span>
      </button>

      <button
        type="button"
        class="quick-action-btn quick-action-btn--subtle"
        title="Скопировать заметку в формате Markdown"
        @click="copyMarkdown"
      >
        <Check v-if="copiedMdToast" :size="15" />
        <Copy v-else :size="15" />
        <span>{{ copiedMdToast ? 'Markdown скопирован' : 'Копировать Markdown' }}</span>
      </button>
    </div>

    <div v-if="note.raw_transcript" class="detail-section">
      <button
        type="button"
        class="transcript-toggle"
        @click="showTranscript = !showTranscript"
      >
        <span>Исходная расшифровка</span>
        <ChevronUp v-if="showTranscript" :size="16" />
        <ChevronDown v-else :size="16" />
      </button>
      <p v-if="showTranscript" class="transcript-body">
        {{ note.raw_transcript }}
      </p>
    </div>

    <div v-if="loadActivity !== null && !note.id.startsWith('local-')" class="detail-section">
      <button
        type="button"
        class="transcript-toggle"
        @click="toggleActivity"
      >
        <span class="activity-toggle-label">
          <History :size="15" />
          <span>История изменений</span>
        </span>
        <ChevronUp v-if="showActivity" :size="16" />
        <ChevronDown v-else :size="16" />
      </button>
      <div v-if="showActivity" class="activity-body">
        <div v-if="loadingActivity" class="activity-empty">Загрузка истории…</div>
        <div v-else-if="activityItems.length === 0" class="activity-empty">Пока нет записей</div>
        <ul v-else class="activity-list">
          <li v-for="act in activityItems" :key="act.id" class="activity-row">
            <span class="activity-main">
              <strong>{{ act.user_label }}</strong> {{ activityActionLabel(act.action) }}
              <span v-if="act.details" class="activity-details">— {{ act.details }}</span>
            </span>
            <span class="activity-time">{{ formatRecordedAt(act.created_at) }}</span>
          </li>
        </ul>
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
  gap: 16px;
}

.detail-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.detail-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  font-size: 0.8rem;
  color: var(--text-muted);
}

.status-text {
  font-weight: 600;
  color: var(--text-secondary);
}

.status-text--busy {
  color: var(--accent-primary-text);
}

.detail-actions {
  display: flex;
  align-items: center;
  gap: 6px;
}

.menu-wrap {
  position: relative;
}

.actions-menu {
  position: absolute;
  top: calc(100% + 6px);
  right: 0;
  z-index: 20;
  min-width: 210px;
  padding: 6px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-strong);
  background: var(--bg-surface);
  box-shadow: var(--shadow-md, 0 10px 25px rgba(0, 0, 0, 0.2));
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.menu-item {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-primary);
  font-size: 0.84rem;
  text-align: left;
}

.menu-item:hover:not(:disabled) {
  background: var(--bg-surface-hover);
}

.menu-item:disabled {
  opacity: 0.6;
  cursor: wait;
}

.menu-item--danger {
  color: var(--status-danger);
}

.menu-divider {
  height: 1px;
  margin: 4px 2px;
  background: var(--border-subtle);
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

.detail-title {
  margin: 0;
  font-size: 1.3rem;
  line-height: 1.25;
  letter-spacing: -0.015em;
}

.detail-summary {
  margin: 0;
  color: var(--text-secondary);
  font-size: 0.95rem;
}

.detail-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.tag-pill {
  padding: 3px 10px;
  border-radius: var(--radius-full);
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
  font-size: 0.8rem;
}

.quick-actions-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.quick-action-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 12px;
  border-radius: var(--radius-md);
  border: 1px solid color-mix(in srgb, var(--accent-primary) 35%, transparent);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-size: 0.84rem;
  font-weight: 600;
}

.quick-action-btn:hover {
  background: color-mix(in srgb, var(--accent-primary) 20%, transparent);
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

.section-header-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.section-heading {
  margin: 0;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 0.85rem;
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
  font-size: 0.78rem;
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

.task-done {
  text-decoration: line-through;
  color: var(--text-muted);
}

.transcript-toggle {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 0;
  border: none;
  border-top: 1px solid var(--border-subtle);
  background: transparent;
  color: var(--text-secondary);
  font-size: 0.875rem;
  font-weight: 600;
}

.transcript-body {
  margin: 0;
  padding: 12px;
  border-radius: var(--radius-md);
  background: var(--bg-surface-muted);
  font-size: 0.875rem;
  color: var(--text-secondary);
  line-height: 1.55;
}

.space-badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border-radius: var(--radius-full);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-size: 0.74rem;
  font-weight: 600;
}

.task-text-wrap {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.task-actor {
  font-size: 0.73rem;
  color: var(--text-muted);
}

.quick-add-task,
.append-row {
  display: flex;
  align-items: center;
  gap: 6px;
}

.quick-add-input {
  flex: 1;
  min-width: 0;
  padding: 7px 10px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-size: 0.86rem;
}

.quick-add-input:focus {
  outline: none;
  border-color: var(--accent-primary);
}

.quick-add-btn,
.append-mic-btn {
  width: 32px;
  height: 32px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface-muted);
  color: var(--text-primary);
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

.quick-add-btn:disabled,
.append-mic-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.append-mic-btn--recording {
  border-color: var(--status-danger);
  background: var(--status-danger-soft);
  color: var(--status-danger);
}

.append-box {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.append-error {
  margin: 0;
  font-size: 0.78rem;
  color: var(--status-danger);
}

.activity-toggle-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.activity-body {
  padding: 10px 12px;
  border-radius: var(--radius-md);
  background: var(--bg-surface-muted);
}

.activity-empty {
  font-size: 0.82rem;
  color: var(--text-muted);
}

.activity-list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.activity-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
  font-size: 0.8rem;
}

.activity-main {
  color: var(--text-secondary);
  min-width: 0;
}

.activity-details {
  color: var(--text-muted);
}

.activity-time {
  flex-shrink: 0;
  font-size: 0.72rem;
  color: var(--text-muted);
}
</style>
