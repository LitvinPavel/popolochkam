<script setup lang="ts">
import { computed, shallowRef } from 'vue'
import { useRouter } from 'vue-router'
import { Check, Copy, Sparkles } from 'lucide-vue-next'
import AiQuestionRow from '@/components/questions/AiQuestionRow.vue'
import { useNotesStore } from '@/stores/notesStore'
import { questionsToMarkdown } from '@/utils/formatters'

type QuestionFilter = 'open' | 'resolved' | 'all'

const router = useRouter()
const store = useNotesStore()

const filter = shallowRef<QuestionFilter>('open')
const copiedAll = shallowRef(false)

const visibleQuestions = computed(() => {
  if (filter.value === 'open') return store.openAiQuestions
  if (filter.value === 'resolved') {
    return store.allAiQuestions.filter((item) => item.question.resolved)
  }
  return store.allAiQuestions
})

async function copyAllOpen() {
  const md = questionsToMarkdown(store.openAiQuestions)
  if (!md) return
  await navigator.clipboard?.writeText(md)
  copiedAll.value = true
  setTimeout(() => {
    copiedAll.value = false
  }, 1800)
}

function openSourceNote(noteId: string) {
  router.push({ path: '/inbox', query: { note: noteId } })
}
</script>

<template>
  <main class="questions-page">
    <header class="questions-header">
      <div>
        <h1 class="page-title">Готовые промпты для AI</h1>
        <p class="page-subtitle">
          Готовые запросы от вашего лица из заметок — скопируйте и вставьте в Gemini или GPT
        </p>
      </div>

      <button
        type="button"
        class="copy-all-btn"
        :disabled="store.openAiQuestions.length === 0"
        @click="copyAllOpen"
      >
        <Check v-if="copiedAll" :size="16" />
        <Copy v-else :size="16" />
        <span>
          {{ copiedAll ? 'Скопировано в Markdown' : `Скопировать открытые (${store.openAiQuestions.length})` }}
        </span>
      </button>
    </header>

    <div class="filter-tabs" role="tablist">
      <button
        type="button"
        role="tab"
        class="tab-pill"
        :class="{ 'tab-pill--active': filter === 'open' }"
        @click="filter = 'open'"
      >
        Открытые ({{ store.openAiQuestions.length }})
      </button>
      <button
        type="button"
        role="tab"
        class="tab-pill"
        :class="{ 'tab-pill--active': filter === 'resolved' }"
        @click="filter = 'resolved'"
      >
        Использованные
      </button>
      <button
        type="button"
        role="tab"
        class="tab-pill"
        :class="{ 'tab-pill--active': filter === 'all' }"
        @click="filter = 'all'"
      >
        Все ({{ store.allAiQuestions.length }})
      </button>
    </div>

    <div v-if="visibleQuestions.length === 0" class="empty-box">
      <Sparkles :size="26" class="empty-icon" />
      <p class="empty-title">Здесь пока пусто</p>
      <p class="empty-sub">
        Когда в заметке появится задача для разбора, AI подготовит готовый промпт для копирования.
      </p>
    </div>

    <div v-else class="questions-list">
      <AiQuestionRow
        v-for="entry in visibleQuestions"
        :key="`${entry.noteId}-${entry.question.id}`"
        :entry="entry"
        @toggle="store.toggleAiQuestion"
        @open-note="openSourceNote"
      />
    </div>
  </main>
</template>

<style scoped>
.questions-page {
  max-width: 900px;
  margin: 0 auto;
  padding: 20px 16px 32px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.questions-header {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
}

.page-title {
  margin: 0;
  font-size: 1.5rem;
  font-weight: 700;
  letter-spacing: -0.02em;
}

.page-subtitle {
  margin: 4px 0 0;
  font-size: 0.9rem;
  color: var(--text-secondary);
}

.copy-all-btn {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 10px 16px;
  border-radius: var(--radius-md);
  border: none;
  background: var(--text-primary);
  color: var(--bg-canvas);
  font-size: 0.875rem;
  font-weight: 600;
}

.copy-all-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.filter-tabs {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.tab-pill {
  padding: 6px 14px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 0.85rem;
  font-weight: 500;
}

.tab-pill--active {
  background: var(--accent-primary);
  color: var(--text-on-accent);
  border-color: var(--accent-primary);
}

.questions-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.empty-box {
  padding: 48px 20px;
  border-radius: var(--radius-lg);
  border: 1px dashed var(--border-strong);
  text-align: center;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
}

.empty-icon {
  color: var(--accent-primary);
  margin-bottom: 4px;
}

.empty-title {
  margin: 0;
  font-weight: 600;
}

.empty-sub {
  margin: 0;
  font-size: 0.875rem;
  color: var(--text-secondary);
  max-width: 400px;
}

@media (min-width: 820px) {
  .questions-page {
    padding: 24px;
  }
}
</style>
