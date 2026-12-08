<script setup lang="ts">
import { computed } from 'vue'
import { Calendar, CheckSquare, Mic, Users } from 'lucide-vue-next'
import type { Note } from '@/types/note'
import { formatDuration, formatRecordedAt, sourceLabel, statusLabel } from '@/utils/formatters'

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

const doneTasks = computed(() => props.note.action_items.filter((i) => i.done).length)

const formattedDueAt = computed(() => {
  if (!props.note.due_at) return null
  return formatRecordedAt(props.note.due_at)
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
    :class="{ 'note-card--selected': selected }"
    tabindex="0"
    role="button"
    @click="emit('select', note.id)"
    @keydown.enter="emit('select', note.id)"
    @keydown.space.prevent="emit('select', note.id)"
  >
    <div class="card-top">
      <div class="card-meta">
        <span class="meta-time">{{ formatRecordedAt(note.recorded_at) }}</span>
        <span class="meta-dot" aria-hidden="true">·</span>
        <span class="meta-source">{{ sourceLabel(note.source) }}</span>
        <span v-if="note.space_name" class="space-pill">
          <Users :size="11" />
          {{ note.space_name }}
        </span>
        <span v-if="note.space_id && note.created_by_label" class="meta-author">
          · {{ note.created_by_label }}
        </span>
        <span v-if="note.duration_sec !== null" class="meta-duration">
          <Mic :size="12" />
          {{ formatDuration(note.duration_sec) }}
        </span>
      </div>

      <span class="status-pill" :class="statusTone">
        {{ statusLabel(note.status) }}
      </span>
    </div>

    <h3 class="card-title">{{ note.title }}</h3>
    <p v-if="note.summary" class="card-summary">{{ note.summary }}</p>

    <div v-if="note.tags.length > 0 || note.action_items.length > 0 || formattedDueAt" class="card-footer">
      <div class="card-tags">
        <span v-for="tag in note.tags" :key="tag" class="tag-pill">#{{ tag }}</span>
      </div>

      <div class="card-counters">
        <span v-if="formattedDueAt" class="counter-pill counter-pill--due" title="Срок / событие">
          <Calendar :size="13" />
          {{ formattedDueAt }}
        </span>
        <span v-if="note.action_items.length > 0" class="counter-pill" title="Задачи / пункты списка">
          <CheckSquare :size="13" />
          {{ doneTasks }}/{{ note.action_items.length }}
        </span>
      </div>
    </div>
  </article>
</template>

<style scoped>
.note-card {
  padding: 14px 16px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  display: flex;
  flex-direction: column;
  gap: 8px;
  cursor: pointer;
  transition: border-color 0.15s ease, transform 0.12s ease, background-color 0.15s ease;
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
  gap: 5px;
  font-size: 0.78rem;
  color: var(--text-muted);
}

.space-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 1px 7px;
  border-radius: var(--radius-full);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-size: 0.72rem;
  font-weight: 600;
}

.meta-author {
  color: var(--text-secondary);
}

.meta-duration {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-family: var(--font-mono);
}

.status-pill {
  flex-shrink: 0;
  padding: 2px 9px;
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

.tone-muted {
  color: var(--text-secondary);
  background: var(--bg-surface-muted);
}

.card-title {
  margin: 0;
  font-size: 1rem;
  font-weight: 600;
  line-height: 1.3;
  color: var(--text-primary);
}

.card-summary {
  margin: 0;
  font-size: 0.875rem;
  color: var(--text-secondary);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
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
  font-size: 0.75rem;
}

.card-counters {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.counter-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 0.78rem;
  color: var(--text-secondary);
}

.counter-pill--due {
  color: var(--accent-primary-text);
  font-weight: 500;
}
</style>
