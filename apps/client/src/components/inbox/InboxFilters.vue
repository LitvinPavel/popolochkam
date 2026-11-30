<script setup lang="ts">
import { Search, X } from 'lucide-vue-next'
import type { NoteStatus } from '@/types/note'

export type StatusFilter = 'all' | 'pending' | 'structured' | 'failed'

interface Props {
  search: string
  statusFilter: StatusFilter
  tagFilter: string | null
  availableTags: string[]
}

interface Emits {
  'update:search': [value: string]
  'update:statusFilter': [value: StatusFilter]
  'update:tagFilter': [value: string | null]
}

defineProps<Props>()
const emit = defineEmits<Emits>()

const statusOptions: { id: StatusFilter; label: string; statuses?: NoteStatus[] }[] = [
  { id: 'all', label: 'Все' },
  { id: 'structured', label: 'Готово' },
  { id: 'pending', label: 'В работе' },
  { id: 'failed', label: 'С ошибкой' }
]
</script>

<template>
  <div class="filters-box">
    <div class="search-wrap">
      <Search :size="16" class="search-icon" />
      <input
        :value="search"
        type="search"
        class="search-input"
        placeholder="Поиск по заголовку, тексту или тегу…"
        @input="emit('update:search', ($event.target as HTMLInputElement).value)"
      />
      <button
        v-if="search"
        type="button"
        class="clear-btn"
        aria-label="Очистить поиск"
        @click="emit('update:search', '')"
      >
        <X :size="14" />
      </button>
    </div>

    <div class="chip-row">
      <button
        v-for="opt in statusOptions"
        :key="opt.id"
        type="button"
        class="filter-chip"
        :class="{ 'filter-chip--active': statusFilter === opt.id }"
        @click="emit('update:statusFilter', opt.id)"
      >
        {{ opt.label }}
      </button>

      <span v-if="availableTags.length > 0" class="chip-divider" aria-hidden="true" />

      <button
        v-for="tag in availableTags"
        :key="tag"
        type="button"
        class="filter-chip filter-chip--tag"
        :class="{ 'filter-chip--active': tagFilter === tag }"
        @click="emit('update:tagFilter', tagFilter === tag ? null : tag)"
      >
        #{{ tag }}
      </button>
    </div>
  </div>
</template>

<style scoped>
.filters-box {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.search-wrap {
  position: relative;
  display: flex;
  align-items: center;
}

.search-icon {
  position: absolute;
  left: 12px;
  color: var(--text-muted);
  pointer-events: none;
}

.search-input {
  width: 100%;
  padding: 10px 36px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  font-size: 0.9rem;
  outline: none;
}

.search-input:focus {
  border-color: var(--border-strong);
}

.clear-btn {
  position: absolute;
  right: 10px;
  border: none;
  background: transparent;
  color: var(--text-muted);
  display: grid;
  place-items: center;
  padding: 4px;
}

.chip-row {
  display: flex;
  align-items: center;
  gap: 6px;
  overflow-x: auto;
  padding-bottom: 2px;
  scrollbar-width: none;
}

.chip-row::-webkit-scrollbar {
  display: none;
}

.chip-divider {
  width: 1px;
  height: 18px;
  background: var(--border-subtle);
  flex-shrink: 0;
  margin: 0 2px;
}

.filter-chip {
  flex-shrink: 0;
  padding: 5px 12px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 0.8125rem;
  font-weight: 500;
}

.filter-chip--active {
  background: var(--accent-primary);
  color: var(--text-on-accent);
  border-color: var(--accent-primary);
}
</style>
