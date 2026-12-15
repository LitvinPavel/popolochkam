<script setup lang="ts">
import { computed } from 'vue'
import { GitMerge, Mic, Users } from 'lucide-vue-next'
import type { Note } from '@/types/note'
import { formatDuration, formatRecordedAt, statusLabel } from '@/utils/formatters'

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
        <span v-if="note.space_name" class="space-pill">
          <Users :size="11" />
          <span>{{ note.space_name }}</span>
        </span>
        <span v-if="note.duration_sec !== null" class="meta-duration">
          <Mic :size="11" />
          <span>{{ formatDuration(note.duration_sec) }}</span>
        </span>
      </div>

      <span v-if="note.status !== 'structured'" class="status-pill" :class="statusTone">
        <span class="status-dot" aria-hidden="true" />
        <span>{{ statusLabel(note.status) }}</span>
      </span>
    </div>

    <h3 class="card-title">{{ note.title }}</h3>
    <p v-if="note.summary" class="card-summary">{{ note.summary }}</p>

    <div v-if="note.tags.length > 0 || note.merge_candidate_note_id" class="card-footer">
      <div class="card-tags">
        <span v-for="tag in note.tags.slice(0, 4)" :key="tag" class="tag-pill">#{{ tag }}</span>
        <span v-if="note.tags.length > 4" class="tag-pill tag-pill--more">
          +{{ note.tags.length - 4 }}
        </span>
      </div>

      <span v-if="note.merge_candidate_note_id" class="merge-pill" title="Найдена похожая заметка">
        <GitMerge :size="11" />
        <span>Похожая</span>
      </span>
    </div>
  </article>
</template>

<style scoped>
.note-card {
  padding: 13px 15px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  display: flex;
  flex-direction: column;
  gap: 6px;
  cursor: pointer;
  transition: border-color 0.15s ease, background-color 0.15s ease;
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
  flex-wrap: nowrap;
  gap: 6px;
  font-size: 0.76rem;
  color: var(--text-muted);
  min-width: 0;
  overflow: hidden;
}

.meta-time {
  white-space: nowrap;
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
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 140px;
}

.meta-duration {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-family: var(--font-mono);
  white-space: nowrap;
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
  white-space: nowrap;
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
  line-height: 1.32;
  color: var(--text-primary);
}

.card-summary {
  margin: 0;
  font-size: 0.86rem;
  color: var(--text-secondary);
  line-height: 1.45;
  display: -webkit-box;
  -webkit-line-clamp: 3;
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
  font-size: 0.73rem;
  white-space: nowrap;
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
</style>
