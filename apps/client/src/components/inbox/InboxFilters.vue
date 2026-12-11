<script setup lang="ts">
import { computed, shallowRef } from 'vue'
import { RotateCcw, Search, SlidersHorizontal, Users, X } from 'lucide-vue-next'
import type { NoteStatus, Space } from '@/types/note'

export type StatusFilter = 'all' | 'pending' | 'structured' | 'failed'

interface Props {
  search: string
  statusFilter: StatusFilter
  tagFilter: string | null
  spaceFilter?: string
  spaces?: Space[]
  availableTags: string[]
  failedCount?: number
}

interface Emits {
  'update:search': [value: string]
  'update:statusFilter': [value: StatusFilter]
  'update:tagFilter': [value: string | null]
  'update:spaceFilter': [value: string]
}

const props = withDefaults(defineProps<Props>(), {
  spaceFilter: 'all',
  spaces: () => [],
  failedCount: 0
})
const emit = defineEmits<Emits>()

const filtersOpen = shallowRef(false)

const primaryStatusOptions: { id: StatusFilter; label: string; statuses?: NoteStatus[] }[] = [
  { id: 'all', label: 'Все' },
  { id: 'structured', label: 'Готово' },
  { id: 'pending', label: 'В работе' }
]

const hasFailedOption = computed(
  () => props.failedCount > 0 || props.statusFilter === 'failed'
)

const extraActiveCount = computed(() => {
  let count = 0
  if (props.tagFilter) count += 1
  if (props.statusFilter === 'failed') count += 1
  return count
})

const hasAnyExtraFilters = computed(
  () => props.availableTags.length > 0 || hasFailedOption.value
)

function resetExtraFilters() {
  emit('update:tagFilter', null)
  if (props.statusFilter === 'failed') {
    emit('update:statusFilter', 'all')
  }
}
</script>

<template>
  <div class="filters-box">
    <div class="search-toolbar">
      <div class="search-wrap">
        <Search :size="16" class="search-icon" />
        <input
          :value="search"
          type="search"
          class="search-input"
          placeholder="Поиск по заметкам и тегам…"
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

      <button
        v-if="hasAnyExtraFilters"
        type="button"
        class="filters-toggle-btn"
        :class="{
          'filters-toggle-btn--open': filtersOpen,
          'filters-toggle-btn--active': extraActiveCount > 0
        }"
        :aria-expanded="filtersOpen"
        @click="filtersOpen = !filtersOpen"
      >
        <SlidersHorizontal :size="15" />
        <span class="filters-toggle-label">Фильтры</span>
        <span v-if="extraActiveCount > 0" class="filters-badge">{{ extraActiveCount }}</span>
      </button>
    </div>

    <div v-if="spaces.length > 0" class="scroll-fade-wrap">
      <div class="chip-row chip-row--spaces" role="group" aria-label="Фильтр по пространствам">
        <button
          type="button"
          class="filter-chip"
          :class="{ 'filter-chip--active': spaceFilter === 'all' }"
          @click="emit('update:spaceFilter', 'all')"
        >
          Все пространства
        </button>
        <button
          type="button"
          class="filter-chip"
          :class="{ 'filter-chip--active': spaceFilter === 'personal' }"
          @click="emit('update:spaceFilter', 'personal')"
        >
          Личные
        </button>
        <button
          v-for="space in spaces"
          :key="space.id"
          type="button"
          class="filter-chip filter-chip--space"
          :class="{ 'filter-chip--active': spaceFilter === space.id }"
          @click="emit('update:spaceFilter', space.id)"
        >
          <Users :size="12" />
          <span>{{ space.name }}</span>
        </button>
      </div>
    </div>

    <div class="scroll-fade-wrap">
      <div class="chip-row chip-row--statuses" role="group" aria-label="Фильтр по статусу">
        <button
          v-for="opt in primaryStatusOptions"
          :key="opt.id"
          type="button"
          class="filter-chip"
          :class="{ 'filter-chip--active': statusFilter === opt.id }"
          @click="emit('update:statusFilter', opt.id)"
        >
          {{ opt.label }}
        </button>
      </div>
    </div>

    <div v-if="filtersOpen && hasAnyExtraFilters" class="extra-filters-panel">
      <div v-if="hasFailedOption" class="extra-section">
        <span class="extra-label">Проблемные</span>
        <div class="extra-chips">
          <button
            type="button"
            class="filter-chip filter-chip--danger"
            :class="{ 'filter-chip--active-danger': statusFilter === 'failed' }"
            @click="emit('update:statusFilter', statusFilter === 'failed' ? 'all' : 'failed')"
          >
            С ошибкой ({{ failedCount }})
          </button>
        </div>
      </div>

      <div v-if="availableTags.length > 0" class="extra-section">
        <div class="extra-header">
          <span class="extra-label">Теги</span>
          <button
            v-if="extraActiveCount > 0"
            type="button"
            class="extra-reset-btn"
            @click="resetExtraFilters"
          >
            <RotateCcw :size="12" />
            <span>Сбросить</span>
          </button>
        </div>
        <div class="extra-chips">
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
    </div>
  </div>
</template>

<style scoped>
.filters-box {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.search-toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
}

.search-wrap {
  position: relative;
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
}

.search-icon {
  position: absolute;
  left: 11px;
  color: var(--text-muted);
  pointer-events: none;
}

.search-input {
  width: 100%;
  padding: 9px 34px;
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
  right: 8px;
  border: none;
  background: transparent;
  color: var(--text-muted);
  display: grid;
  place-items: center;
  padding: 4px;
}

.filters-toggle-btn {
  flex-shrink: 0;
  height: 39px;
  padding: 0 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 0.84rem;
  font-weight: 500;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.filters-toggle-btn:hover,
.filters-toggle-btn--open {
  border-color: var(--border-strong);
  background: var(--bg-surface-hover);
  color: var(--text-primary);
}

.filters-toggle-btn--active {
  border-color: var(--accent-primary);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-weight: 600;
}

.filters-badge {
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  border-radius: var(--radius-full);
  background: var(--accent-primary);
  color: var(--text-on-accent);
  font-size: 0.72rem;
  font-weight: 700;
  display: inline-grid;
  place-items: center;
}

.scroll-fade-wrap {
  position: relative;
  min-width: 0;
}

.chip-row {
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

.chip-row::-webkit-scrollbar {
  display: none;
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

.filter-chip--tag {
  font-size: 0.78rem;
  padding: 4px 10px;
}

.filter-chip--space {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.filter-chip--active {
  background: var(--accent-primary);
  color: var(--text-on-accent);
  border-color: var(--accent-primary);
}

.filter-chip--danger {
  color: var(--status-danger);
  border-color: color-mix(in srgb, var(--status-danger) 35%, transparent);
  background: var(--status-danger-soft);
}

.filter-chip--active-danger {
  background: var(--status-danger);
  color: #fff;
  border-color: var(--status-danger);
}

.extra-filters-panel {
  padding: 10px 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.extra-section {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.extra-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.extra-label {
  font-size: 0.72rem;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--text-muted);
}

.extra-reset-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border-radius: var(--radius-full);
  border: none;
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
  font-size: 0.74rem;
  font-weight: 500;
}

.extra-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
</style>
