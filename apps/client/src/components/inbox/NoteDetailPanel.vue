<script setup lang="ts">
import { computed, shallowRef, watch } from 'vue'
import {
  AlertTriangle,
  Check,
  ChevronDown,
  ChevronUp,
  Copy,
  Download,
  Pause,
  Play,
  RotateCcw,
  Sparkles,
  Trash2,
  X
} from 'lucide-vue-next'
import type { Note } from '@/types/note'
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
}

interface Emits {
  close: []
  toggleAction: [noteId: string, itemId: string]
  toggleQuestion: [noteId: string, questionId: string]
  reprocess: [noteId: string]
  delete: [noteId: string]
}

const props = withDefaults(defineProps<Props>(), {
  showClose: false
})
const emit = defineEmits<Emits>()

const showTranscript = shallowRef(false)
const isPlayingMock = shallowRef(false)
const copiedId = shallowRef<string | null>(null)
const exportedToast = shallowRef(false)

watch(
  () => props.note.id,
  () => {
    isPlayingMock.value = false
    showTranscript.value = false
  }
)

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

    <h2 class="detail-title">{{ note.title }}</h2>
    <p class="detail-summary">{{ note.summary }}</p>

    <div v-if="note.tags.length > 0" class="detail-tags">
      <span v-for="tag in note.tags" :key="tag" class="tag-pill">#{{ tag }}</span>
    </div>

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
        :aria-label="isPlayingMock ? 'Пауза' : 'Прослушать оригинал'"
        @click="isPlayingMock = !isPlayingMock"
      >
        <Pause v-if="isPlayingMock" :size="16" />
        <Play v-else :size="16" />
      </button>
      <div class="audio-track">
        <div class="audio-progress" :class="{ 'audio-progress--active': isPlayingMock }" />
      </div>
      <span class="audio-duration">{{ formatDuration(note.duration_sec) }}</span>
    </div>

    <div v-if="note.action_items.length > 0" class="detail-section">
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
        <span>Вопросы для AI</span>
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
            <span>{{ q.text }}</span>
          </label>
          <button
            type="button"
            class="copy-btn"
            title="Скопировать вопрос"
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

.audio-progress--active {
  width: 68%;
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
