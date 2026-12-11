<script setup lang="ts">
import { ref, shallowRef } from 'vue'
import { useRouter } from 'vue-router'
import {
  ArrowUpRight,
  CalendarRange,
  Loader2,
  RotateCcw,
  Send,
  Sparkles,
  Users
} from 'lucide-vue-next'
import type {
  NotesAskResponse,
  WeeklyDigestResponse
} from '@/services/sync/ApiSyncTransport'
import { useNotesStore } from '@/stores/notesStore'
import { useSpacesStore } from '@/stores/spacesStore'
import { formatRecordedAt } from '@/utils/formatters'

type AssistantTab = 'ask' | 'digest'

const router = useRouter()
const store = useNotesStore()
const spacesStore = useSpacesStore()

const activeTab = shallowRef<AssistantTab>('ask')
const spaceFilter = shallowRef<'all' | 'personal' | string>('all')

const askQuestion = shallowRef('')
const askLoading = shallowRef(false)
const askError = shallowRef<string | null>(null)
const askResult = ref<NotesAskResponse | null>(null)

const digestDays = shallowRef<7 | 14 | 30>(7)
const digestLoading = shallowRef(false)
const digestError = shallowRef<string | null>(null)
const digestData = ref<WeeklyDigestResponse | null>(null)

const QUICK_ASK_PROMPTS = [
  'Какие у меня открытые задачи?',
  'Что нового по проектам?',
  'Какие идеи я недавно записывал?'
]

function switchTab(tab: AssistantTab) {
  activeTab.value = tab
  if (tab === 'digest' && !digestData.value && !digestLoading.value) {
    void loadDigest(digestDays.value)
  }
}

function selectSpace(space: string) {
  spaceFilter.value = space
  if (activeTab.value === 'digest') {
    void loadDigest(digestDays.value)
  }
}

function openNote(noteId: string) {
  void router.push({ path: '/inbox', query: { note: noteId } })
}

function openTag(tag: string) {
  void router.push({ path: '/inbox', query: { tag } })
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
</script>

<template>
  <main class="assistant-page">
    <div class="assistant-header">
      <div class="assistant-title-row">
        <Sparkles :size="20" class="accent-icon" />
        <h1 class="page-title">Ассистент</h1>
      </div>

      <div class="mode-tabs" role="tablist" aria-label="Режим ассистента">
        <button
          type="button"
          role="tab"
          class="mode-tab"
          :class="{ 'mode-tab--active': activeTab === 'ask' }"
          :aria-selected="activeTab === 'ask'"
          @click="switchTab('ask')"
        >
          <Sparkles :size="15" />
          <span>Вопросы</span>
        </button>
        <button
          type="button"
          role="tab"
          class="mode-tab"
          :class="{ 'mode-tab--active': activeTab === 'digest' }"
          :aria-selected="activeTab === 'digest'"
          @click="switchTab('digest')"
        >
          <CalendarRange :size="15" />
          <span>Обзор недели</span>
        </button>
      </div>
    </div>

    <div v-if="spacesStore.spaces.length > 0" class="space-tabs-wrap">
      <div class="space-tabs" role="tablist" aria-label="Область поиска">
        <button
          type="button"
          class="space-tab"
          :class="{ 'space-tab--active': spaceFilter === 'all' }"
          @click="selectSpace('all')"
        >
          Все
        </button>
        <button
          type="button"
          class="space-tab"
          :class="{ 'space-tab--active': spaceFilter === 'personal' }"
          @click="selectSpace('personal')"
        >
          Личное
        </button>
        <button
          v-for="space in spacesStore.spaces"
          :key="space.id"
          type="button"
          class="space-tab"
          :class="{ 'space-tab--active': spaceFilter === space.id }"
          @click="selectSpace(space.id)"
        >
          <Users :size="13" />
          <span>{{ space.name }}</span>
        </button>
      </div>
    </div>

    <section v-if="activeTab === 'ask'" class="assistant-card" aria-label="Спросить у заметок">
      <header class="card-head">
        <h2 class="card-title">Спросить у заметок</h2>
        <p class="card-subtitle">
          Ищет по смыслу в ваших заметках и формирует ответ со ссылками на источники
        </p>
      </header>

      <form class="ask-form" @submit.prevent="submitAsk()">
        <input
          v-model="askQuestion"
          type="text"
          class="ask-input"
          placeholder="Например: что купить к даче или какие задачи открыты?"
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

      <div class="ask-suggestions">
        <button
          v-for="prompt in QUICK_ASK_PROMPTS"
          :key="prompt"
          type="button"
          class="ask-chip"
          :disabled="askLoading"
          @click="submitAsk(prompt)"
        >
          {{ prompt }}
        </button>
      </div>

      <p v-if="askError" class="ask-error">{{ askError }}</p>

      <div v-if="askResult" class="ask-answer-box">
        <p class="ask-answer-text">{{ askResult.answer }}</p>

        <div v-if="askResult.sources.length > 0" class="ask-sources">
          <span class="section-label">Источники</span>
          <div class="sources-grid">
            <button
              v-for="(src, idx) in askResult.sources"
              :key="src.id"
              type="button"
              class="source-card"
              @click="openNote(src.id)"
            >
              <div class="source-top">
                <span class="source-num">[{{ idx + 1 }}]</span>
                <span class="source-title">{{ src.title }}</span>
                <ArrowUpRight :size="14" class="source-arrow" />
              </div>
              <span class="source-date">{{ formatRecordedAt(src.recorded_at) }}</span>
              <span v-if="src.snippet" class="source-snippet">{{ src.snippet }}</span>
            </button>
          </div>
        </div>
      </div>
    </section>

    <section v-else class="assistant-card" aria-label="Обзор недели">
      <header class="digest-head">
        <div>
          <h2 class="card-title">Обзор за {{ digestDays }} дн.</h2>
          <p class="card-subtitle">Сводка по заметкам, идеям и незавершённым задачам</p>
        </div>

        <div class="digest-controls">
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
            class="icon-refresh-btn"
            title="Обновить обзор"
            aria-label="Обновить обзор"
            :disabled="digestLoading"
            @click="loadDigest(digestDays)"
          >
            <RotateCcw :size="15" :class="{ 'spin-icon': digestLoading }" />
          </button>
        </div>
      </header>

      <div v-if="digestLoading && !digestData" class="digest-loading">
        <Loader2 :size="18" class="spin-icon" />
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

        <div v-if="digestData.top_topics.length > 0" class="digest-subsection">
          <span class="section-label">Частые темы</span>
          <div class="ask-suggestions">
            <button
              v-for="topic in digestData.top_topics"
              :key="topic.tag"
              type="button"
              class="ask-chip"
              @click="openTag(topic.tag)"
            >
              #{{ topic.tag }} ({{ topic.count }})
            </button>
          </div>
        </div>

        <div v-if="digestData.open_tasks.length > 0" class="digest-subsection">
          <span class="section-label">Незавершённые задачи</span>
          <div class="digest-tasks-list">
            <button
              v-for="(task, idx) in digestData.open_tasks.slice(0, 8)"
              :key="`${task.note_id}-${idx}`"
              type="button"
              class="digest-task-btn"
              @click="openNote(task.note_id)"
            >
              <span class="digest-task-text">{{ task.text }}</span>
              <span class="digest-task-note">{{ task.note_title }}</span>
            </button>
          </div>
        </div>

        <div v-if="digestData.highlight_notes.length > 0" class="digest-subsection">
          <span class="section-label">Заметки периода</span>
          <div class="sources-grid">
            <button
              v-for="(item, idx) in digestData.highlight_notes"
              :key="item.id"
              type="button"
              class="source-card"
              @click="openNote(item.id)"
            >
              <div class="source-top">
                <span class="source-num">[{{ idx + 1 }}]</span>
                <span class="source-title">{{ item.title }}</span>
                <ArrowUpRight :size="14" class="source-arrow" />
              </div>
              <span class="source-date">{{ formatRecordedAt(item.recorded_at) }}</span>
            </button>
          </div>
        </div>
      </template>
    </section>
  </main>
</template>

<style scoped>
.assistant-page {
  max-width: 820px;
  width: 100%;
  margin: 0 auto;
  padding: 16px 16px 32px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.assistant-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.assistant-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.accent-icon {
  color: var(--accent-primary);
  flex-shrink: 0;
}

.page-title {
  margin: 0;
  font-size: 1.3rem;
  font-weight: 700;
  letter-spacing: -0.02em;
  white-space: nowrap;
}

.mode-tabs {
  display: inline-grid;
  grid-template-columns: repeat(2, auto);
  padding: 3px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface-muted);
  gap: 3px;
  flex-shrink: 0;
}

.mode-tab {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 6px 12px;
  border: none;
  border-radius: var(--radius-full);
  background: transparent;
  color: var(--text-secondary);
  font-size: 0.82rem;
  font-weight: 500;
  white-space: nowrap;
}

.mode-tab--active {
  background: var(--bg-surface);
  color: var(--text-primary);
  box-shadow: var(--shadow-sm);
  font-weight: 600;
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
  white-space: nowrap;
}

.space-tab--active {
  border-color: var(--accent-primary);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-weight: 600;
}

.assistant-card {
  padding: 16px;
  border-radius: var(--radius-lg);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.card-head {
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.card-title {
  margin: 0;
  font-size: 1.05rem;
  font-weight: 700;
  white-space: nowrap;
}

.card-subtitle {
  margin: 0;
  font-size: 0.84rem;
  color: var(--text-secondary);
  line-height: 1.4;
}

.ask-form {
  display: flex;
  gap: 8px;
}

.ask-input {
  flex: 1;
  min-width: 0;
  padding: 10px 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface-muted);
  color: var(--text-primary);
  font-size: 0.92rem;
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
  white-space: nowrap;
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
  padding: 5px 11px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
  font-size: 0.79rem;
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
  gap: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--border-subtle);
}

.ask-answer-text {
  margin: 0;
  font-size: 0.92rem;
  line-height: 1.55;
  white-space: pre-line;
}

.ask-sources,
.digest-subsection {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.section-label {
  font-size: 0.75rem;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--text-muted);
}

.sources-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 8px;
}

.source-card {
  text-align: left;
  padding: 10px 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  display: flex;
  flex-direction: column;
  gap: 4px;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.source-card:hover {
  border-color: var(--accent-primary);
  background: var(--bg-surface-hover);
}

.source-top {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 0.84rem;
  font-weight: 600;
  color: var(--text-primary);
}

.source-num {
  color: var(--accent-primary-text);
  flex-shrink: 0;
}

.source-title {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.source-arrow {
  flex-shrink: 0;
  color: var(--text-muted);
}

.source-date {
  font-size: 0.74rem;
  color: var(--text-muted);
}

.source-snippet {
  font-size: 0.79rem;
  color: var(--text-secondary);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.digest-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}

.digest-controls {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.digest-period-tabs {
  display: inline-flex;
  gap: 4px;
}

.digest-period-btn {
  padding: 4px 9px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
  font-size: 0.76rem;
  font-weight: 500;
  white-space: nowrap;
}

.digest-period-btn--active {
  border-color: var(--accent-primary);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-weight: 600;
}

.icon-refresh-btn {
  width: 30px;
  height: 30px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  color: var(--text-secondary);
  display: grid;
  place-items: center;
}

.digest-loading {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 20px 0;
  color: var(--text-secondary);
  font-size: 0.88rem;
}

.digest-stats-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

@media (min-width: 560px) {
  .digest-stats-grid {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}

.digest-stat {
  padding: 10px 12px;
  border-radius: var(--radius-md);
  background: var(--bg-canvas);
  border: 1px solid var(--border-subtle);
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.digest-stat-val {
  font-size: 1.15rem;
  font-weight: 700;
  color: var(--text-primary);
}

.digest-stat-label {
  font-size: 0.74rem;
  color: var(--text-muted);
  white-space: nowrap;
}

.digest-tasks-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.digest-task-btn {
  text-align: left;
  padding: 8px 11px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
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
  font-size: 0.85rem;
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
  max-width: 120px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.spin-icon {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

@media (min-width: 820px) {
  .assistant-page {
    padding: 24px;
    gap: 16px;
  }
}
</style>
