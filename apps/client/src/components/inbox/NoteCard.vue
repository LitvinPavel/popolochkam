<script setup lang="ts">
import { computed } from 'vue'
import { Calendar, CheckSquare, FileText, GitMerge, Lightbulb, Mic, Users } from 'lucide-vue-next'
import type { Note } from '@/types/note'
import { formatDueAt, formatDuration, formatRecordedAt, isDueOverdue, noteKindLabel, resolveNoteKind, statusLabel } from '@/utils/formatters'

interface Props {
  note: Note
  selected?: boolean
}

interface Emits {
  select: [noteId: string]
}

const props = withDefaults(defineProps<Props>(), {
  selected: false
})
const emit = defineEmits<Emits>()

const totalTasks = computed(() => props.note.action_items.length)
const doneTasks = computed(() => props.note.action_items.filter((i) => i.done).length)
const taskProgressPct = computed(() => {
  if (totalTasks.value === 0) return 0
  return Math.round((doneTasks.value / totalTasks.value) * 100)
})
const allTasksDone = computed(
  () => totalTasks.value > 0 && doneTasks.value === totalTasks.value
)

const noteKind = computed(() => resolveNoteKind(props.note))
const kindLabel = computed(() => noteKindLabel(noteKind.value))

const formattedDueAt = computed(() => {
  if (!props.note.due_at) return null
  return formatDueAt(props.note.due_at) || formatRecordedAt(props.note.due_at)
})

const isOverdue = computed(() => {
  if (!props.note.due_at) return false
  if (totalTasks.value > 0 && allTasksDone.value) return false
  return isDueOverdue(props.note.due_at)
})

const statusTone = computed(() => {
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
</script>

<template>
  <article
    class="note-card"
    :class="[{ 'note-card--selected': selected }, `note-card--kind-${noteKind}`]"
    tabindex="0"
    role="button"
    @click="emit('select', note.id)"
    @keydown.enter="emit('select', note.id)"
    @keydown.space.prevent="emit('select', note.id)"
  >
    <div class="card-top">
      <div class="card-meta">
        <span class="kind-pill" :class="`kind-pill--${noteKind}`">
          <CheckSquare v-if="noteKind === 'task'" :size="11" />
          <Lightbulb v-else-if="noteKind === 'idea'" :size="11" />
          <Calendar v-else-if="noteKind === 'event'" :size="11" />
          <FileText v-else :size="11" />
          <span>{{ kindLabel }}</span>
        </span>
        <span class="meta-time">{{ formatRecordedAt(note.recorded_at) }}</span>
        <span v-if="note.space_name" class="space-pill">
          <Users :size="11" />
          {{ note.space_name }}
        </span>
        <span v-if="note.duration_sec !== null" class="meta-duration">
          <Mic :size="11" />
          {{ formatDuration(note.duration_sec) }}
        </span>
      </div>

      <span class="status-pill" :class="statusTone">
        <span class="status-dot" aria-hidden="true" />
        {{ statusLabel(note.status) }}
      </span>
    </div>

    <h3 class="card-title">{{ note.title }}</h3>
    <p v-if="note.summary" class="card-summary">{{ note.summary }}</p>

    <div v-if="totalTasks > 0" class="task-progress-row" :title="`Выполнено ${doneTasks} из ${totalTasks}`">
      <div class="task-progress-track" aria-hidden="true">
        <div
          class="task-progress-fill"
          :class="{ 'task-progress-fill--done': allTasksDone }"
          :style="{ width: `${taskProgressPct}%` }"
        />
      </div>
      <span class="task-progress-label" :class="{ 'task-progress-label--done': allTasksDone }">
        <CheckSquare :size="13" />
        <span>{{ doneTasks }} из {{ totalTasks }}</span>
        <span class="task-progress-pct">· {{ taskProgressPct }}%</span>
      </span>
    </div>

    <div v-if="note.tags.length > 0 || formattedDueAt" class="card-footer">
      <div class="card-tags">
        <span v-for="tag in note.tags.slice(0, 4)" :key="tag" class="tag-pill">#{{ tag }}</span>
        <span v-if="note.tags.length > 4" class="tag-pill tag-pill--more">
          +{{ note.tags.length - 4 }}
        </span>
      </div>

      <span v-if="note.merge_candidate_note_id" class="merge-pill" title="Найдена похожая заметка">
        <GitMerge :size="11" />
        <span>Похожая заметка</span>
      </span>

      <span v-if="formattedDueAt" class="due-pill" :class="{ 'due-pill--overdue': isOverdue }" title="Срок / событие">
        <Calendar :size="12" />
        {{ formattedDueAt }}
      </span>
    </div>
  </article>
</template>

<style scoped>
.note-card {
  padding: 13px 15px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  border-left-width: 3px;
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  display: flex;
  flex-direction: column;
  gap: 7px;
  cursor: pointer;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.note-card--kind-task {
  border-left-color: var(--accent-primary);
}

.note-card--kind-idea {
  border-left-color: var(--status-warning);
}

.note-card--kind-event {
  border-left-color: #7c3aed;
}

.note-card--kind-note {
  border-left-color: var(--border-strong);
}

.note-card:hover {
  border-color: var(--border-strong);
  background: var(--bg-surface-hover);
}

@media (min-width: 960px) {
  .note-card--selected {
    border-color: var(--accent-primary);
    box-shadow: 0 0 0 1px var(--accent-primary);
  }
}

.card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.card-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  font-size: 0.76rem;
  color: var(--text-muted);
}

.kind-pill {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 1px 7px;
  border-radius: var(--radius-full);
  font-size: 0.71rem;
  font-weight: 600;
  white-space: nowrap;
}

.kind-pill--task {
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
}

.kind-pill--idea {
  background: var(--status-warning-soft);
  color: var(--status-warning);
}

.kind-pill--event {
  background: rgba(124, 58, 237, 0.12);
  color: #6d28d9;
}

.kind-pill--note {
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
}

.space-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 1px 7px;
  border-radius: var(--radius-full);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-size: 0.71rem;
  font-weight: 600;
}

.meta-duration {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-family: var(--font-mono);
}

.status-pill {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 8px;
  border-radius: var(--radius-full);
  font-size: 0.71rem;
  font-weight: 600;
}

.status-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}

.tone-success {
  color: var(--status-success);
  background: color-mix(in srgb, var(--status-success) 10%, transparent);
}

.tone-warning {
  color: var(--status-warning);
  background: var(--status-warning-soft);
}

.tone-danger {
  color: var(--status-danger);
  background: var(--status-danger-soft);
}

.tone-muted {
  color: var(--text-secondary);
  background: var(--bg-surface-muted);
}

.card-title {
  margin: 0;
  font-size: 0.98rem;
  font-weight: 600;
  line-height: 1.3;
  color: var(--text-primary);
}

.card-summary {
  margin: 0;
  font-size: 0.85rem;
  color: var(--text-secondary);
  line-height: 1.4;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.task-progress-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding-top: 2px;
}

.task-progress-track {
  flex: 1;
  height: 6px;
  border-radius: var(--radius-full);
  background: var(--bg-surface-muted);
  overflow: hidden;
}

.task-progress-fill {
  height: 100%;
  min-width: 2px;
  border-radius: var(--radius-full);
  background: var(--accent-primary);
  transition: width 0.25s ease;
}

.task-progress-fill--done {
  background: var(--status-success);
}

.task-progress-label {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 0.76rem;
  font-weight: 600;
  color: var(--text-secondary);
}

.task-progress-label--done {
  color: var(--status-success);
}

.task-progress-pct {
  color: var(--text-muted);
  font-weight: 500;
}

.card-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-top: 2px;
}

.card-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}

.tag-pill {
  padding: 2px 8px;
  border-radius: var(--radius-full);
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
  font-size: 0.73rem;
}

.tag-pill--more {
  color: var(--text-muted);
}

.merge-pill {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 7px;
  border-radius: var(--radius-full);
  background: var(--status-warning-soft);
  color: var(--status-warning);
  font-size: 0.71rem;
  font-weight: 600;
  white-space: nowrap;
}

.due-pill {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 7px;
  border-radius: var(--radius-full);
  background: var(--accent-primary-soft);
  font-size: 0.74rem;
  color: var(--accent-primary-text);
  font-weight: 600;
  white-space: nowrap;
}

.due-pill--overdue {
  background: var(--status-danger-soft);
  color: var(--status-danger);
}
</style>
