<script setup lang="ts">
import { shallowRef } from 'vue'
import { ArrowUpRight, Check, Copy } from 'lucide-vue-next'
import PromptText from '@/components/common/PromptText.vue'
import type { FlattenedAiQuestion } from '@/types/note'
import { formatRecordedAt } from '@/utils/formatters'

interface Props {
  entry: FlattenedAiQuestion
}

interface Emits {
  toggle: [noteId: string, questionId: string]
  openNote: [noteId: string]
}

const props = defineProps<Props>()
const emit = defineEmits<Emits>()

const copied = shallowRef(false)

async function copyText() {
  await navigator.clipboard?.writeText(props.entry.question.text)
  copied.value = true
  setTimeout(() => {
    copied.value = false
  }, 1400)
}
</script>

<template>
  <article
    class="question-row"
    :class="{ 'question-row--resolved': entry.question.resolved }"
  >
    <div class="row-main">
      <label class="row-check">
        <input
          type="checkbox"
          :checked="entry.question.resolved"
          @change="emit('toggle', entry.noteId, entry.question.id)"
        />
        <span class="question-text">
          <PromptText :text="entry.question.text" />
        </span>
      </label>

      <div class="row-meta">
        <button
          type="button"
          class="source-link"
          @click="emit('openNote', entry.noteId)"
        >
          <span>{{ entry.noteTitle }}</span>
          <ArrowUpRight :size="13" />
        </button>
        <span class="meta-date">{{ formatRecordedAt(entry.recordedAt) }}</span>
        <span v-for="tag in entry.tags" :key="tag" class="tag-pill">#{{ tag }}</span>
      </div>
    </div>

    <button
      type="button"
      class="copy-pill"
      :title="copied ? 'Скопировано' : 'Скопировать промпт'"
      @click="copyText"
    >
      <Check v-if="copied" :size="15" />
      <Copy v-else :size="15" />
      <span>{{ copied ? 'Готово' : 'Копировать' }}</span>
    </button>
  </article>
</template>

<style scoped>
.question-row {
  padding: 14px 16px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
}

.question-row--resolved {
  opacity: 0.62;
}

.question-row--resolved .question-text {
  text-decoration: line-through;
}

.row-main {
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex: 1;
}

.row-check {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  cursor: pointer;
}

.row-check input {
  margin-top: 4px;
  width: 16px;
  height: 16px;
  accent-color: var(--accent-primary);
}

.question-text {
  font-size: 0.98rem;
  font-weight: 500;
  line-height: 1.4;
}

.row-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  padding-left: 26px;
  font-size: 0.78rem;
  color: var(--text-muted);
}

.source-link {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 0;
  border: none;
  background: transparent;
  color: var(--accent-primary-text);
  font-weight: 500;
}

.source-link:hover {
  text-decoration: underline;
}

.tag-pill {
  padding: 1px 7px;
  border-radius: var(--radius-full);
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
}

.copy-pill {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 12px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface-hover);
  color: var(--text-primary);
  font-size: 0.8rem;
  font-weight: 500;
}

.copy-pill:hover {
  border-color: var(--accent-primary);
  color: var(--accent-primary);
}

@media (max-width: 560px) {
  .question-row {
    flex-direction: column;
  }

  .copy-pill {
    align-self: flex-end;
  }
}
</style>
