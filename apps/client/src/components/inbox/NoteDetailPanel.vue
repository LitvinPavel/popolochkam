<script setup lang="ts">
import { computed, onUnmounted, ref, shallowRef, watch } from 'vue'
import {
  AlertTriangle,
  Check,
  ChevronDown,
  ChevronUp,
  Copy,
  Download,
  Pause,
  Pencil,
  Play,
  Plus,
  RotateCcw,
  Sparkles,
  Trash2,
  X
} from 'lucide-vue-next'
import PromptText from '@/components/common/PromptText.vue'
import { QUICK_TAGS } from '@/data/mockNotes'
import type { NotePatchPayload } from '@/services/sync/ApiSyncTransport'
import type { ActionItem, Note } from '@/types/note'
import {
  formatDuration,
  formatRecordedAt,
  noteToMarkdown,
  sourceLabel,
  statusLabel
} from '@/utils/formatters'

interface Props {
  note: Note
  showClose?: boolean
  resolveAudio?: (note: Note) => Promise<string | null>
}

interface Emits {
  close: []
  toggleAction: [noteId: string, itemId: string]
  toggleQuestion: [noteId: string, questionId: string]
  updateNote: [noteId: string, patch: NotePatchPayload]
  reprocess: [noteId: string, tags?: string[]]
  delete: [noteId: string]
}

const props = withDefaults(defineProps<Props>(), {
  showClose: false,
  resolveAudio: undefined
})
const emit = defineEmits<Emits>()

const showTranscript = shallowRef(false)
const isPlaying = shallowRef(false)
const audioProgressPct = shallowRef(0)
const copiedId = shallowRef<string | null>(null)
const exportedToast = shallowRef(false)

const isEditing = shallowRef(false)
const draftTitle = shallowRef('')
const draftSummary = shallowRef('')
const draftTagsInput = shallowRef('')
const draftActions = ref<ActionItem[]>([])

let audioEl: HTMLAudioElement | null = null
let activeObjectUrl: string | null = null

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
    showTranscript.value = false
    isEditing.value = false
  }
)

onUnmounted(resetAudioPlayer)

function startEditing() {
  draftTitle.value = props.note.title
  draftSummary.value = props.note.summary
  draftTagsInput.value = props.note.tags.join(', ')
  draftActions.value = props.note.action_items.map((a) => ({ ...a }))
  isEditing.value = true
}

function cancelEditing() {
  isEditing.value = false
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
    action_items: actionItems
  })
  isEditing.value = false
}

function switchCategoryAndReprocess(tag: string) {
  const withoutQuick = props.note.tags.filter((t) => !QUICK_TAGS.includes(t))
  const nextTags = props.note.tags.includes(tag)
    ? withoutQuick
    : [tag, ...withoutQuick]
  emit('reprocess', props.note.id, nextTags)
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

async function copyQuestion(id: string, text: string) {
  await navigator.clipboard?.writeText(text)
  copiedId.value = id
  setTimeout(() => {
    if (copiedId.value === id) copiedId.value = null
  }, 1500)
}

function downloadMarkdown() {
  const blob = new Blob([markdownContent.value], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `${props.note.title.slice(0, 40).replace(/\s+/g, '_')}.md`
  link.click()
  URL.revokeObjectURL(url)
  exportedToast.value = true
  setTimeout(() => {
    exportedToast.value = false
  }, 1600)
}
</script>

<template>
  <section class="detail-panel" aria-label="Детали заметки">
    <header class="detail-header">
      <div class="detail-meta">
        <span>{{ formatRecordedAt(note.recorded_at) }}</span>
        <span>·</span>
        <span>{{ sourceLabel(note.source) }}</span>
        <span>·</span>
        <span class="status-text">{{ statusLabel(note.status) }}</span>
      </div>

      <div class="detail-actions">
        <button
          v-if="!isEditing"
          type="button"
          class="action-icon-btn"
          title="Редактировать заметку"
          @click="startEditing"
        >
          <Pencil :size="15" />
        </button>
        <button
          v-if="!note.id.startsWith('local-')"
          type="button"
          class="action-icon-btn"
          title="Пересобрать через AI"
          @click="emit('reprocess', note.id)"
        >
          <RotateCcw :size="15" />
        </button>
        <button
          type="button"
          class="action-icon-btn"
          title="Экспорт в Markdown (.md)"
          @click="downloadMarkdown"
        >
          <Check v-if="exportedToast" :size="16" />
          <Download v-else :size="16" />
        </button>
        <button
          type="button"
          class="action-icon-btn action-icon-btn--danger"
          title="Удалить заметку"
          @click="emit('delete', note.id)"
        >
          <Trash2 :size="16" />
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
      <h2 class="detail-title">{{ note.title }}</h2>
      <p class="detail-summary">{{ note.summary }}</p>

      <div v-if="note.tags.length > 0" class="detail-tags">
        <span v-for="tag in note.tags" :key="tag" class="tag-pill">#{{ tag }}</span>
      </div>

      <div v-if="!note.id.startsWith('local-')" class="reprocess-tags-row">
        <span class="reprocess-label">Категория AI:</span>
        <button
          v-for="tag in QUICK_TAGS"
          :key="tag"
          type="button"
          class="category-chip"
          :class="{ 'category-chip--active': note.tags.includes(tag) }"
          title="Переключить категорию и пересобрать заметку"
          @click="switchCategoryAndReprocess(tag)"
        >
          #{{ tag }}
        </button>
      </div>
    </template>

    <div v-if="note.status === 'failed'" class="error-banner">
      <div class="error-info">
        <AlertTriangle :size="18" />
        <span>{{ note.error_message || 'Не удалось обработать заметку' }}</span>
      </div>
      <button type="button" class="retry-btn" @click="emit('reprocess', note.id)">
        <RotateCcw :size="14" />
        <span>Повторить LLM</span>
      </button>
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

    <div v-if="!isEditing && note.action_items.length > 0" class="detail-section">
      <h3 class="section-heading">Задачи</h3>
      <ul class="task-list">
        <li v-for="item in note.action_items" :key="item.id" class="task-row">
          <label class="task-label">
            <input
              type="checkbox"
              class="task-checkbox"
              :checked="item.done"
              @change="emit('toggleAction', note.id, item.id)"
            />
            <span :class="{ 'task-done': item.done }">{{ item.text }}</span>
          </label>
        </li>
      </ul>
    </div>

    <div v-if="note.ai_questions.length > 0" class="detail-section">
      <h3 class="section-heading">
        <Sparkles :size="15" />
        <span>Запросы для AI</span>
      </h3>
      <ul class="question-list">
        <li
          v-for="q in note.ai_questions"
          :key="q.id"
          class="question-card"
          :class="{ 'question-card--resolved': q.resolved }"
        >
          <label class="question-check">
            <input
              type="checkbox"
              :checked="q.resolved"
              @change="emit('toggleQuestion', note.id, q.id)"
            />
            <PromptText :text="q.text" />
          </label>
          <button
            type="button"
            class="copy-btn"
            title="Скопировать промпт"
            @click="copyQuestion(q.id, q.text)"
          >
            <Check v-if="copiedId === q.id" :size="14" />
            <Copy v-else :size="14" />
          </button>
        </li>
      </ul>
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

.detail-actions {
  display: flex;
  align-items: center;
  gap: 6px;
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

.reprocess-tags-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.reprocess-label {
  font-size: 0.78rem;
  color: var(--text-muted);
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

.task-list,
.question-list {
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

.question-card {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 12px;
  border-radius: var(--radius-md);
  background: var(--accent-primary-soft);
  font-size: 0.9rem;
}

.question-card--resolved {
  opacity: 0.6;
}

.question-card--resolved span {
  text-decoration: line-through;
}

.question-check {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  cursor: pointer;
}

.question-check input {
  margin-top: 3px;
  accent-color: var(--accent-primary);
}

.copy-btn {
  flex-shrink: 0;
  padding: 5px;
  border-radius: var(--radius-sm);
  border: none;
  background: transparent;
  color: var(--accent-primary-text);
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
</style>
