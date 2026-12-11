<script setup lang="ts">
import { computed, onUnmounted, ref, shallowRef, watch } from 'vue'
import { useRoute } from 'vue-router'
import {
  ArrowUpRight,
  CalendarRange,
  Loader2,
  RotateCcw,
  Send,
  Sparkles,
  Users,
  X
} from 'lucide-vue-next'
import InboxFilters, {
  type SyncStatusFilter,
  type TaskFilter
} from '@/components/inbox/InboxFilters.vue'
import NoteCard from '@/components/inbox/NoteCard.vue'
import NoteDetailPanel from '@/components/inbox/NoteDetailPanel.vue'
import type {
  NotesAskResponse,
  WeeklyDigestResponse
} from '@/services/sync/ApiSyncTransport'
import { useNotesStore } from '@/stores/notesStore'
import { useSpacesStore } from '@/stores/spacesStore'
import { formatRecordedAt, pluralizeNotes } from '@/utils/formatters'

const route = useRoute()
const store = useNotesStore()
const spacesStore = useSpacesStore()

const search = shallowRef('')
const taskFilter = shallowRef<TaskFilter>('all')
const syncFilter = shallowRef<SyncStatusFilter>('all')
const tagFilter = shallowRef<string | null>(null)
const spaceFilter = shallowRef<'all' | 'personal' | string>('all')
const selectedId = shallowRef<string | null>(null)
const mobileDetailOpen = shallowRef(false)

const askPanelOpen = shallowRef(false)
const askQuestion = shallowRef('')
const askLoading = shallowRef(false)
const askError = shallowRef<string | null>(null)
const askResult = ref<NotesAskResponse | null>(null)
const digestPanelOpen = shallowRef(false)
const digestDays = shallowRef<7 | 14 | 30>(7)
const digestLoading = shallowRef(false)
const digestError = shallowRef<string | null>(null)
const digestData = ref<WeeklyDigestResponse | null>(null)
const semanticHitRanks = ref<Map<string, number>>(new Map())
let semanticSearchTimer: ReturnType<typeof setTimeout> | null = null

const QUICK_ASK_PROMPTS = [
  'Какие у меня открытые задачи?',
  'Что нового по проектам?',
  'Какие идеи я недавно записывал?'
]

const hasActiveFilters = computed(() =>
  Boolean(
    search.value.trim() ||
      taskFilter.value !== 'all' ||
      syncFilter.value !== 'all' ||
      tagFilter.value ||
      spaceFilter.value !== 'all'
  )
)

const spaceScopedNotes = computed(() =>
  store.sortedNotes.filter((note) => {
    if (spaceFilter.value === 'personal' && note.space_id) return false
    if (
      spaceFilter.value !== 'all' &&
      spaceFilter.value !== 'personal' &&
      note.space_id !== spaceFilter.value
    ) {
      return false
    }
    return true
  })
)

const inProgressCount = computed(
  () => spaceScopedNotes.value.filter((n) => n.action_items.some((a) => !a.done)).length
)

const pendingSyncCount = computed(
  () =>
    spaceScopedNotes.value.filter((n) =>
      ['pending_sync', 'uploading', 'queued', 'transcribed'].includes(n.status)
    ).length
)

const failedCount = computed(
  () => spaceScopedNotes.value.filter((n) => n.status === 'failed').length
)

function resetFilters() {
  search.value = ''
  taskFilter.value = 'all'
  syncFilter.value = 'all'
  tagFilter.value = null
  spaceFilter.value = 'all'
  semanticHitRanks.value = new Map()
}

watch([search, spaceFilter], ([qRaw, spaceVal]) => {
  if (semanticSearchTimer !== null) {
    clearTimeout(semanticSearchTimer)
    semanticSearchTimer = null
  }
  const trimmed = qRaw.trim()
  if (trimmed.length < 3 || store.isOffline) {
    semanticHitRanks.value = new Map()
    return
  }
  semanticSearchTimer = setTimeout(async () => {
    const hits = await store.searchNotesSemantic(trimmed, spaceVal)
    if (search.value.trim() !== trimmed) return
    if (!hits) {
      semanticHitRanks.value = new Map()
      return
    }
    const next = new Map<string, number>()
    hits.forEach((n, idx) => next.set(n.id, idx))
    semanticHitRanks.value = next
  }, 320)
})

const filteredNotes = computed(() => {
  const q = search.value.trim().toLowerCase()
  const ranks = semanticHitRanks.value
  const base = spaceScopedNotes.value.filter((note) => {
    if (taskFilter.value === 'in_progress') {
      if (!note.action_items.some((a) => !a.done)) return false
    } else if (taskFilter.value === 'done') {
      if (note.action_items.length > 0) {
        if (!note.action_items.every((a) => a.done)) return false
      } else if (note.status !== 'structured') {
        return false
      }
    }

    if (syncFilter.value === 'failed' && note.status !== 'failed') return false
    if (
      syncFilter.value === 'pending' &&
      !['pending_sync', 'uploading', 'queued', 'transcribed'].includes(note.status)
    ) {
      return false
    }

    if (tagFilter.value && !note.tags.includes(tagFilter.value)) return false

    if (q) {
      if (ranks.has(note.id)) return true
      const hay = [
        note.title,
        note.summary,
        note.raw_transcript ?? '',
        note.space_name ?? '',
        ...note.tags,
        ...note.action_items.map((a) => a.text)
      ]
        .join(' ')
        .toLowerCase()
      if (!hay.includes(q)) return false
    }
    return true
  })

  if (q && ranks.size > 0) {
    return [...base].sort((a, b) => {
      const ra = ranks.get(a.id) ?? Number.MAX_SAFE_INTEGER
      const rb = ranks.get(b.id) ?? Number.MAX_SAFE_INTEGER
      return ra - rb
    })
  }
  return base
})

const selectedNote = computed(() => {
  if (filteredNotes.value.length === 0) return null
  return (
    filteredNotes.value.find((n) => n.id === selectedId.value) ??
    filteredNotes.value[0]
  )
})

const isMobileSheetVisible = computed(() => mobileDetailOpen.value && Boolean(selectedNote.value))

watch(isMobileSheetVisible, (open) => {
  if (typeof document !== 'undefined') {
    document.body.style.overflow = open ? 'hidden' : ''
  }
})

onUnmounted(() => {
  if (semanticSearchTimer !== null) {
    clearTimeout(semanticSearchTimer)
  }
  if (typeof document !== 'undefined') {
    document.body.style.overflow = ''
  }
})

watch(
  () => route.query.note,
  (noteId) => {
    if (typeof noteId === 'string' && noteId) {
      selectedId.value = noteId
      mobileDetailOpen.value = true
    }
  },
  { immediate: true }
)

function handleSelect(noteId: string) {
  selectedId.value = noteId
  mobileDetailOpen.value = true
}

function openNoteFromSource(noteId: string) {
  const visible = filteredNotes.value.some((n) => n.id === noteId)
  if (!visible) {
    resetFilters()
  }
  selectedId.value = noteId
  mobileDetailOpen.value = true
}

async function submitAsk(preset?: string) {
  const q = (preset ?? askQuestion.value).trim()
  if (preset) {
    askQuestion.value = preset
  }
  if (q.length < 2 || askLoading.value) return

  askLoading.value = true
  askError.value = null
  try {
    askResult.value = await store.askKnowledgeBase(q, spaceFilter.value)
  } catch (err) {
    askError.value = err instanceof Error ? err.message : 'Не удалось получить ответ'
  } finally {
    askLoading.value = false
  }
}

async function loadDigest(days = digestDays.value) {
  digestDays.value = days as 7 | 14 | 30
  digestLoading.value = true
  digestError.value = null
  try {
    digestData.value = await store.fetchWeeklyDigest(days, spaceFilter.value)
  } catch (err) {
    digestError.value = err instanceof Error ? err.message : 'Не удалось загрузить обзор'
  } finally {
    digestLoading.value = false
  }
}

function toggleDigestPanel() {
  digestPanelOpen.value = !digestPanelOpen.value
  if (digestPanelOpen.value) {
    askPanelOpen.value = false
    if (!digestData.value) {
      void loadDigest(digestDays.value)
    }
  }
}

function handleDelete(noteId: string) {
  store.deleteNote(noteId)
  mobileDetailOpen.value = false
  if (selectedId.value === noteId) {
    selectedId.value = null
  }
}
</script>

<template>
  <main class="inbox-page">
    <div class="inbox-header">
      <div class="inbox-title-row">
        <h1 class="page-title">Полочки</h1>
        <span class="page-subtitle">
          {{ filteredNotes.length }} {{ pluralizeNotes(filteredNotes.length) }}
        </span>
      </div>
      <div class="header-actions">
        <span v-if="store.isInitialLoading" class="loading-pill">
          <Loader2 :size="14" class="spin-icon" />
          <span>Загрузка…</span>
        </span>
        <button
          type="button"
          class="ask-toggle-btn"
          :class="{ 'ask-toggle-btn--active': digestPanelOpen }"
          @click="toggleDigestPanel"
        >
          <CalendarRange :size="15" />
          <span>Обзор недели</span>
        </button>
        <button
          type="button"
          class="ask-toggle-btn"
          :class="{ 'ask-toggle-btn--active': askPanelOpen }"
          @click="askPanelOpen = !askPanelOpen; if (askPanelOpen) digestPanelOpen = false"
        >
          <Sparkles :size="15" />
          <span>Спросить у заметок</span>
        </button>
      </div>
    </div>

    <section v-if="askPanelOpen" class="ask-panel" aria-label="Разговор с базой заметок">
      <div class="ask-panel-head">
        <div class="ask-panel-title">
          <Sparkles :size="15" />
          <span>Спросить у своей базы заметок</span>
        </div>
        <button
          type="button"
          class="ask-close-btn"
          aria-label="Закрыть панель вопросов"
          @click="askPanelOpen = false"
        >
          <X :size="15" />
        </button>
      </div>

      <form class="ask-form" @submit.prevent="submitAsk()">
        <input
          v-model="askQuestion"
          type="text"
          class="ask-input"
          placeholder="Например: что я планировал купить к даче или какие задачи открыты?"
          :disabled="askLoading"
        />
        <button
          type="submit"
          class="ask-submit-btn"
          :disabled="askLoading || askQuestion.trim().length < 2"
        >
          <Loader2 v-if="askLoading" :size="15" class="spin-icon" />
          <Send v-else :size="15" />
          <span>{{ askLoading ? 'Думаю…' : 'Спросить' }}</span>
        </button>
      </form>

      <div v-if="!askResult && !askLoading" class="ask-suggestions">
        <button
          v-for="prompt in QUICK_ASK_PROMPTS"
          :key="prompt"
          type="button"
          class="ask-chip"
          @click="submitAsk(prompt)"
        >
          {{ prompt }}
        </button>
      </div>

      <p v-if="askError" class="ask-error">{{ askError }}</p>

      <div v-if="askResult" class="ask-answer-box">
        <p class="ask-answer-text">{{ askResult.answer }}</p>
        <div v-if="askResult.sources.length > 0" class="ask-sources">
          <span class="ask-sources-label">Источники:</span>
          <div class="ask-sources-list">
            <button
              v-for="(src, idx) in askResult.sources"
              :key="src.id"
              type="button"
              class="ask-source-btn"
              @click="openNoteFromSource(src.id)"
            >
              <div class="ask-source-top">
                <span class="ask-source-num">[{{ idx + 1 }}]</span>
                <span class="ask-source-title">{{ src.title }}</span>
                <ArrowUpRight :size="13" class="ask-source-arrow" />
              </div>
              <span class="ask-source-date">{{ formatRecordedAt(src.recorded_at) }}</span>
              <span v-if="src.snippet" class="ask-source-snippet">{{ src.snippet }}</span>
            </button>
          </div>
        </div>
      </div>
    </section>

    <section v-if="digestPanelOpen" class="digest-panel" aria-label="Еженедельный AI-обзор">
      <div class="ask-panel-head">
        <div class="ask-panel-title">
          <CalendarRange :size="15" />
          <span>AI-обзор за {{ digestDays }} дн.</span>
        </div>
        <div class="digest-head-controls">
          <div class="digest-period-tabs">
            <button
              v-for="d in ([7, 14, 30] as const)"
              :key="d"
              type="button"
              class="digest-period-btn"
              :class="{ 'digest-period-btn--active': digestDays === d }"
              :disabled="digestLoading"
              @click="loadDigest(d)"
            >
              {{ d }}д
            </button>
          </div>
          <button
            type="button"
            class="ask-close-btn"
            title="Обновить обзор"
            :disabled="digestLoading"
            @click="loadDigest(digestDays)"
          >
            <RotateCcw :size="14" :class="{ 'spin-icon': digestLoading }" />
          </button>
          <button
            type="button"
            class="ask-close-btn"
            aria-label="Закрыть обзор"
            @click="digestPanelOpen = false"
          >
            <X :size="15" />
          </button>
        </div>
      </div>

      <div v-if="digestLoading && !digestData" class="digest-loading">
        <Loader2 :size="16" class="spin-icon" />
        <span>Собираем статистику и идеи недели…</span>
      </div>

      <p v-else-if="digestError" class="ask-error">{{ digestError }}</p>

      <template v-else-if="digestData">
        <div class="digest-stats-grid">
          <div class="digest-stat">
            <span class="digest-stat-val">{{ digestData.total_notes }}</span>
            <span class="digest-stat-label">заметок</span>
          </div>
          <div class="digest-stat">
            <span class="digest-stat-val">{{ digestData.ideas_count }}</span>
            <span class="digest-stat-label">идей</span>
          </div>
          <div class="digest-stat">
            <span class="digest-stat-val">{{ digestData.open_tasks_count }}</span>
            <span class="digest-stat-label">открыто задач</span>
          </div>
          <div class="digest-stat">
            <span class="digest-stat-val">{{ digestData.completed_tasks_count }}</span>
            <span class="digest-stat-label">выполнено</span>
          </div>
        </div>

        <p class="ask-answer-text">{{ digestData.ai_summary }}</p>

        <div v-if="digestData.top_topics.length > 0" class="digest-topics">
          <span class="ask-sources-label">Частые темы:</span>
          <div class="ask-suggestions">
            <button
              v-for="topic in digestData.top_topics"
              :key="topic.tag"
              type="button"
              class="ask-chip"
              @click="tagFilter = tagFilter === topic.tag ? null : topic.tag"
            >
              #{{ topic.tag }} ({{ topic.count }})
            </button>
          </div>
        </div>

        <div v-if="digestData.open_tasks.length > 0" class="digest-subsection">
          <span class="ask-sources-label">Незавершённые задачи:</span>
          <div class="digest-tasks-list">
            <button
              v-for="(task, idx) in digestData.open_tasks.slice(0, 6)"
              :key="`${task.note_id}-${idx}`"
              type="button"
              class="digest-task-btn"
              @click="openNoteFromSource(task.note_id)"
            >
              <span class="digest-task-text">{{ task.text }}</span>
              <span class="digest-task-note">{{ task.note_title }}</span>
            </button>
          </div>
        </div>

        <div v-if="digestData.highlight_notes.length > 0" class="ask-sources">
          <span class="ask-sources-label">Заметки периода:</span>
          <div class="ask-sources-list">
            <button
              v-for="(item, idx) in digestData.highlight_notes"
              :key="item.id"
              type="button"
              class="ask-source-btn"
              @click="openNoteFromSource(item.id)"
            >
              <div class="ask-source-top">
                <span class="ask-source-num">[{{ idx + 1 }}]</span>
                <span class="ask-source-title">{{ item.title }}</span>
                <ArrowUpRight :size="13" class="ask-source-arrow" />
              </div>
              <span class="ask-source-date">{{ formatRecordedAt(item.recorded_at) }}</span>
            </button>
          </div>
        </div>
      </template>
    </section>

    <div
      v-if="spacesStore.spaces.length > 0"
      class="space-tabs-wrap"
    >
      <div
        class="space-tabs"
        role="tablist"
        aria-label="Фильтр по пространствам"
      >
        <button
          type="button"
          class="space-tab"
          :class="{ 'space-tab--active': spaceFilter === 'all' }"
          @click="spaceFilter = 'all'"
        >
          Все
        </button>
        <button
          type="button"
          class="space-tab"
          :class="{ 'space-tab--active': spaceFilter === 'personal' }"
          @click="spaceFilter = 'personal'"
        >
          Личное
        </button>
        <button
          v-for="space in spacesStore.spaces"
          :key="space.id"
          type="button"
          class="space-tab"
          :class="{ 'space-tab--active': spaceFilter === space.id }"
          @click="spaceFilter = space.id"
        >
          <Users :size="13" />
          <span>{{ space.name }}</span>
        </button>
      </div>
    </div>

    <InboxFilters
      v-model:search="search"
      v-model:task-filter="taskFilter"
      v-model:sync-filter="syncFilter"
      v-model:tag-filter="tagFilter"
      :available-tags="store.allTags"
      :in-progress-count="inProgressCount"
      :pending-count="pendingSyncCount"
      :failed-count="failedCount"
    />

    <div v-if="store.isInitialLoading && filteredNotes.length === 0" class="empty-state">
      <Loader2 :size="22" class="spin-icon" />
      <p class="empty-title">Загружаем заметки…</p>
    </div>

    <div v-else-if="filteredNotes.length === 0" class="empty-state">
      <p class="empty-title">Ничего не найдено</p>
      <p class="empty-subtitle">
        {{
          hasActiveFilters
            ? 'Попробуйте сбросить фильтры или изменить запрос.'
            : 'Запишите первую голосовую или текстовую мысль.'
        }}
      </p>
      <button
        v-if="hasActiveFilters"
        type="button"
        class="empty-reset-btn"
        @click="resetFilters"
      >
        Сбросить фильтры
      </button>
    </div>

    <div v-else class="inbox-split">
      <div class="notes-list">
        <NoteCard
          v-for="note in filteredNotes"
          :key="note.id"
          :note="note"
          :selected="selectedNote?.id === note.id"
          @select="handleSelect"
        />
      </div>

      <div v-if="selectedNote" class="detail-desktop">
        <NoteDetailPanel
          :note="selectedNote"
          :processing-step="store.processingSteps[selectedNote.id] ?? null"
          :resolve-audio="store.getPlayableAudioUrl"
          @toggle-action="store.toggleActionItem"
          @add-action="store.addActionItem"
          @append="store.appendToNote"
          @update-note="store.updateNoteFields"
          @transcribe="store.transcribeNote"
          @structure="store.structureNote"
          @reprocess="store.reprocessNote"
          @delete="handleDelete"
          @select-note="openNoteFromSource"
        />
      </div>
    </div>

    <Teleport to="body">
      <div
        v-if="isMobileSheetVisible && selectedNote"
        class="mobile-sheet-backdrop"
        @click.self="mobileDetailOpen = false"
      >
        <div class="mobile-sheet" role="dialog" aria-modal="true" :aria-label="selectedNote.title">
          <NoteDetailPanel
            :note="selectedNote"
            :processing-step="store.processingSteps[selectedNote.id] ?? null"
            :resolve-audio="store.getPlayableAudioUrl"
            show-close
            @close="mobileDetailOpen = false"
            @toggle-action="store.toggleActionItem"
            @add-action="store.addActionItem"
            @append="store.appendToNote"
            @update-note="store.updateNoteFields"
            @transcribe="store.transcribeNote"
            @structure="store.structureNote"
            @reprocess="store.reprocessNote"
            @delete="handleDelete"
            @select-note="openNoteFromSource"
          />
        </div>
      </div>
    </Teleport>
  </main>
</template>

<style scoped>
.inbox-page {
  max-width: 1200px;
  margin: 0 auto;
  padding: 14px 16px 32px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.inbox-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.ask-toggle-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 0.8125rem;
  font-weight: 500;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.ask-toggle-btn:hover {
  border-color: var(--border-strong);
  background: var(--bg-surface-hover);
  color: var(--text-primary);
}

.ask-toggle-btn--active {
  border-color: var(--accent-primary);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-weight: 600;
}

.ask-panel {
  padding: 14px;
  border-radius: var(--radius-lg);
  border: 1px solid var(--accent-primary);
  background: var(--bg-surface);
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.ask-panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.ask-panel-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--accent-primary-text);
}

.ask-close-btn {
  border: none;
  background: transparent;
  color: var(--text-muted);
  padding: 4px;
  display: grid;
  place-items: center;
}

.ask-form {
  display: flex;
  gap: 8px;
}

.ask-input {
  flex: 1;
  min-width: 0;
  padding: 9px 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface-muted);
  font-size: 0.9rem;
  outline: none;
}

.ask-input:focus {
  border-color: var(--accent-primary);
  background: var(--bg-surface);
}

.ask-submit-btn {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 0 14px;
  border-radius: var(--radius-md);
  border: none;
  background: var(--accent-primary);
  color: var(--text-on-accent);
  font-size: 0.85rem;
  font-weight: 600;
}

.ask-submit-btn:disabled {
  opacity: 0.5;
}

.ask-suggestions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.ask-chip {
  padding: 4px 10px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
  font-size: 0.78rem;
}

.ask-chip:hover {
  border-color: var(--border-strong);
  color: var(--text-primary);
}

.ask-error {
  margin: 0;
  color: var(--status-danger);
  font-size: 0.85rem;
}

.ask-answer-box {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-top: 6px;
  border-top: 1px solid var(--border-subtle);
}

.ask-answer-text {
  margin: 0;
  font-size: 0.9rem;
  line-height: 1.5;
  white-space: pre-line;
}

.ask-sources {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.ask-sources-label {
  font-size: 0.75rem;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--text-muted);
}

.ask-sources-list {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 8px;
}

.ask-source-btn {
  text-align: left;
  padding: 8px 10px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface-muted);
  display: flex;
  flex-direction: column;
  gap: 3px;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.ask-source-btn:hover {
  border-color: var(--accent-primary);
  background: var(--bg-surface-hover);
}

.ask-source-top {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 0.82rem;
  font-weight: 600;
  color: var(--text-primary);
}

.ask-source-num {
  color: var(--accent-primary-text);
}

.ask-source-title {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ask-source-arrow {
  flex-shrink: 0;
  color: var(--text-muted);
}

.ask-source-date {
  font-size: 0.72rem;
  color: var(--text-muted);
}

.ask-source-snippet {
  font-size: 0.78rem;
  color: var(--text-secondary);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.digest-panel {
  padding: 14px;
  border-radius: var(--radius-lg);
  border: 1px solid var(--accent-primary);
  background: var(--bg-surface);
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.digest-head-controls {
  display: flex;
  align-items: center;
  gap: 6px;
}

.digest-period-tabs {
  display: inline-flex;
  gap: 4px;
}

.digest-period-btn {
  padding: 3px 8px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
  font-size: 0.75rem;
  font-weight: 500;
}

.digest-period-btn--active {
  border-color: var(--accent-primary);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-weight: 600;
}

.digest-loading {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--text-secondary);
  font-size: 0.86rem;
}

.digest-stats-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
}

.digest-stat {
  padding: 8px 10px;
  border-radius: var(--radius-md);
  background: var(--bg-surface-muted);
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.digest-stat-val {
  font-size: 1.1rem;
  font-weight: 700;
  color: var(--text-primary);
}

.digest-stat-label {
  font-size: 0.72rem;
  color: var(--text-muted);
}

.digest-topics,
.digest-subsection {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.digest-tasks-list {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.digest-task-btn {
  text-align: left;
  padding: 7px 10px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface-muted);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.digest-task-btn:hover {
  border-color: var(--accent-primary);
  background: var(--bg-surface-hover);
}

.digest-task-text {
  font-size: 0.84rem;
  color: var(--text-primary);
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.digest-task-note {
  font-size: 0.74rem;
  color: var(--text-muted);
  flex-shrink: 0;
  max-width: 140px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.inbox-title-row {
  display: flex;
  align-items: baseline;
  gap: 10px;
}

.page-title {
  margin: 0;
  font-size: 1.4rem;
  font-weight: 700;
  letter-spacing: -0.02em;
}

.page-subtitle {
  font-size: 0.85rem;
  color: var(--text-muted);
}

.loading-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border-radius: var(--radius-full);
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
  font-size: 0.8rem;
}

.space-tabs-wrap {
  position: relative;
  min-width: 0;
}

.space-tabs {
  display: flex;
  align-items: center;
  gap: 6px;
  overflow-x: auto;
  padding: 1px 16px 2px 0;
  scrollbar-width: none;
  scroll-padding-inline: 16px;
  -webkit-mask-image: linear-gradient(to right, #000 0%, #000 calc(100% - 20px), transparent 100%);
  mask-image: linear-gradient(to right, #000 0%, #000 calc(100% - 20px), transparent 100%);
}

.space-tabs::-webkit-scrollbar {
  display: none;
}

.space-tab {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 12px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 0.8125rem;
  font-weight: 500;
}

.space-tab--active {
  border-color: var(--accent-primary);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-weight: 600;
}

.inbox-split {
  display: grid;
  grid-template-columns: 1fr;
  gap: 18px;
  align-items: start;
}

.notes-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.detail-desktop {
  display: none;
}

.empty-state {
  padding: 48px 20px;
  text-align: center;
  border-radius: var(--radius-lg);
  border: 1px dashed var(--border-strong);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
}

.empty-title {
  margin: 0;
  font-weight: 600;
}

.empty-subtitle {
  margin: 0;
  font-size: 0.9rem;
  color: var(--text-secondary);
}

.empty-reset-btn {
  margin-top: 8px;
  padding: 7px 14px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-primary);
  font-size: 0.85rem;
  font-weight: 500;
}

.empty-reset-btn:hover {
  background: var(--bg-surface-hover);
}

.mobile-sheet-backdrop {
  position: fixed;
  inset: 0;
  z-index: 70;
  background: rgba(9, 12, 16, 0.62);
  backdrop-filter: blur(4px);
  display: flex;
  align-items: flex-end;
  padding: calc(12px + var(--safe-top)) 10px calc(12px + var(--safe-bottom));
}

.mobile-sheet {
  width: 100%;
  max-height: calc(100dvh - 24px - var(--safe-top) - var(--safe-bottom));
  overflow-y: auto;
  -webkit-overflow-scrolling: touch;
  overscroll-behavior: contain;
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-md);
}

.spin-icon {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

@media (min-width: 960px) {
  .inbox-page {
    padding: 24px;
    gap: 14px;
  }

  .inbox-split {
    grid-template-columns: minmax(340px, 430px) 1fr;
  }

  .detail-desktop {
    display: block;
    position: sticky;
    top: 76px;
  }

  .mobile-sheet-backdrop {
    display: none;
  }
}
</style>
