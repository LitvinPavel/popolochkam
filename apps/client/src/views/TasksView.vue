<script setup lang="ts">
import { computed, shallowRef } from 'vue'
import { RouterLink } from 'vue-router'
import {
  ArrowUpRight,
  Calendar,
  CheckCircle2,
  Clock,
  Inbox,
  Search,
  Users,
  X
} from 'lucide-vue-next'
import { useNotesStore } from '@/stores/notesStore'
import { useSpacesStore } from '@/stores/spacesStore'
import type { ActionItem } from '@/types/note'
import { formatRecordedAt } from '@/utils/formatters'

type TaskBucket = 'today' | 'upcoming' | 'no_due' | 'done'
type TaskGroupFilter = 'all' | TaskBucket

interface FlatTask {
  key: string
  noteId: string
  noteTitle: string
  noteRecordedAt: string
  noteDueAt: string | null
  isOverdue: boolean
  bucket: TaskBucket
  spaceId: string | null
  spaceName: string | null
  tags: string[]
  item: ActionItem
}

const store = useNotesStore()
const spacesStore = useSpacesStore()

const activeFilter = shallowRef<TaskGroupFilter>('all')
const spaceFilter = shallowRef<'all' | 'personal' | string>('all')
const search = shallowRef('')

function classifyBucket(done: boolean, dueAt: string | null): { bucket: TaskBucket; isOverdue: boolean } {
  if (done) {
    return { bucket: 'done', isOverdue: false }
  }
  if (!dueAt) {
    return { bucket: 'no_due', isOverdue: false }
  }
  const dueDate = new Date(dueAt)
  if (Number.isNaN(dueDate.getTime())) {
    return { bucket: 'no_due', isOverdue: false }
  }
  const now = new Date()
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 0, 0, 0, 0)
  const endOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 23, 59, 59, 999)
  if (dueDate.getTime() < startOfToday.getTime()) {
    return { bucket: 'today', isOverdue: true }
  }
  if (dueDate.getTime() <= endOfToday.getTime()) {
    return { bucket: 'today', isOverdue: false }
  }
  return { bucket: 'upcoming', isOverdue: false }
}

const spaceScopedTasks = computed<FlatTask[]>(() => {
  const list: FlatTask[] = []
  for (const note of store.sortedNotes) {
    if (spaceFilter.value === 'personal' && note.space_id) continue
    if (
      spaceFilter.value !== 'all' &&
      spaceFilter.value !== 'personal' &&
      note.space_id !== spaceFilter.value
    ) {
      continue
    }

    const dueAt = note.due_at ?? null
    for (const item of note.action_items) {
      const { bucket, isOverdue } = classifyBucket(item.done, dueAt)
      list.push({
        key: `${note.id}:${item.id}`,
        noteId: note.id,
        noteTitle: note.title || 'Без названия',
        noteRecordedAt: note.recorded_at,
        noteDueAt: dueAt,
        isOverdue,
        bucket,
        spaceId: note.space_id ?? null,
        spaceName: note.space_name ?? null,
        tags: note.tags,
        item
      })
    }
  }
  return list
})

const searchedTasks = computed(() => {
  const q = search.value.trim().toLowerCase()
  if (!q) return spaceScopedTasks.value
  return spaceScopedTasks.value.filter((t) => {
    const hay = [t.item.text, t.noteTitle, t.spaceName ?? '', ...t.tags].join(' ').toLowerCase()
    return hay.includes(q)
  })
})

const counts = computed<Record<TaskGroupFilter, number>>(() => {
  const res: Record<TaskGroupFilter, number> = {
    all: 0,
    today: 0,
    upcoming: 0,
    no_due: 0,
    done: 0
  }
  for (const t of searchedTasks.value) {
    res[t.bucket] += 1
    if (t.bucket !== 'done') {
      res.all += 1
    }
  }
  return res
})

const filterOptions = computed<Array<{ id: TaskGroupFilter; label: string; count: number }>>(() => [
  { id: 'all', label: 'Активные', count: counts.value.all },
  { id: 'today', label: 'Сегодня', count: counts.value.today },
  { id: 'upcoming', label: 'Предстоящие', count: counts.value.upcoming },
  { id: 'no_due', label: 'Без срока', count: counts.value.no_due },
  { id: 'done', label: 'Выполненные', count: counts.value.done }
])

const sections = computed<Array<{ id: TaskBucket; title: string; items: FlatTask[] }>>(() => {
  const order: Array<{ id: TaskBucket; title: string }> =
    activeFilter.value === 'all'
      ? [
          { id: 'today', title: 'Сегодня' },
          { id: 'upcoming', title: 'Предстоящие' },
          { id: 'no_due', title: 'Без срока' }
        ]
      : [
          {
            id: activeFilter.value,
            title: filterOptions.value.find((o) => o.id === activeFilter.value)?.label ?? 'Задачи'
          }
        ]

  return order
    .map((sec) => ({
      id: sec.id,
      title: sec.title,
      items: searchedTasks.value.filter((t) => t.bucket === sec.id)
    }))
    .filter((sec) => sec.items.length > 0)
})

function toggleTask(task: FlatTask) {
  store.toggleActionItem(task.noteId, task.item.id)
}
</script>

<template>
  <main class="tasks-page">
    <div class="tasks-header">
      <div class="tasks-title-row">
        <h1 class="page-title">Задачи</h1>
        <span class="page-subtitle">{{ counts.all }} активных</span>
      </div>
    </div>

    <div class="search-wrap">
      <Search :size="16" class="search-icon" />
      <input
        v-model="search"
        type="search"
        class="search-input"
        placeholder="Поиск по задачам и заметкам…"
      />
      <button
        v-if="search"
        type="button"
        class="clear-btn"
        aria-label="Очистить поиск"
        @click="search = ''"
      >
        <X :size="14" />
      </button>
    </div>

    <div class="scroll-fade-wrap">
      <div class="chip-row" role="tablist" aria-label="Фильтр задач по срокам и статусу">
        <button
          v-for="opt in filterOptions"
          :key="opt.id"
          type="button"
          class="filter-chip"
          :class="{ 'filter-chip--active': activeFilter === opt.id }"
          @click="activeFilter = opt.id"
        >
          <span>{{ opt.label }}</span>
          <span v-if="opt.count > 0" class="chip-count">{{ opt.count }}</span>
        </button>
      </div>
    </div>

    <div v-if="spacesStore.spaces.length > 0" class="scroll-fade-wrap">
      <div class="chip-row" role="group" aria-label="Фильтр по пространствам">
        <button
          type="button"
          class="filter-chip"
          :class="{ 'filter-chip--active': spaceFilter === 'all' }"
          @click="spaceFilter = 'all'"
        >
          Все пространства
        </button>
        <button
          type="button"
          class="filter-chip"
          :class="{ 'filter-chip--active': spaceFilter === 'personal' }"
          @click="spaceFilter = 'personal'"
        >
          Личные
        </button>
        <button
          v-for="space in spacesStore.spaces"
          :key="space.id"
          type="button"
          class="filter-chip filter-chip--space"
          :class="{ 'filter-chip--active': spaceFilter === space.id }"
          @click="spaceFilter = space.id"
        >
          <Users :size="12" />
          <span>{{ space.name }}</span>
        </button>
      </div>
    </div>

    <div v-if="sections.length === 0" class="empty-state">
      <CheckCircle2 :size="26" class="empty-icon" />
      <p class="empty-title">
        {{
          search.trim()
            ? 'По запросу задачи не найдены'
            : activeFilter === 'done'
              ? 'Пока нет выполненных задач'
              : 'Нет активных задач в этой категории'
        }}
      </p>
      <p class="empty-subtitle">
        Задачи автоматически появляются здесь из ваших голосовых и текстовых заметок.
      </p>
    </div>

    <div v-else class="tasks-sections">
      <section v-for="sec in sections" :key="sec.id" class="task-group">
        <div class="group-header">
          <h2 class="group-title">{{ sec.title }}</h2>
          <span class="group-count">{{ sec.items.length }}</span>
        </div>

        <ul class="task-cards">
          <li v-for="task in sec.items" :key="task.key" class="task-card">
            <label class="task-check-wrap">
              <input
                type="checkbox"
                class="task-checkbox"
                :checked="task.item.done"
                @change="toggleTask(task)"
              />
              <span class="task-body">
                <span class="task-text" :class="{ 'task-text--done': task.item.done }">
                  {{ task.item.text }}
                </span>
                <span class="task-meta-row">
                  <span
                    v-if="task.noteDueAt"
                    class="task-due"
                    :class="{ 'task-due--overdue': task.isOverdue }"
                  >
                    <Clock v-if="task.isOverdue" :size="11" />
                    <Calendar v-else :size="11" />
                    <span>{{ task.isOverdue ? 'Просрочено · ' : '' }}{{ formatRecordedAt(task.noteDueAt) }}</span>
                  </span>

                  <span v-if="task.spaceName" class="task-space">
                    <Users :size="11" />
                    <span>{{ task.spaceName }}</span>
                  </span>

                  <RouterLink
                    :to="{ name: 'note-detail', params: { id: task.noteId } }"
                    class="task-source-link"
                    title="Открыть исходную заметку"
                  >
                    <Inbox :size="11" />
                    <span class="task-source-title">{{ task.noteTitle }}</span>
                    <ArrowUpRight :size="12" />
                  </RouterLink>
                </span>
              </span>
            </label>
          </li>
        </ul>
      </section>
    </div>
  </main>
</template>

<style scoped>
.tasks-page {
  max-width: 860px;
  margin: 0 auto;
  padding: 14px 16px 36px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.tasks-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.tasks-title-row {
  display: flex;
  align-items: baseline;
  gap: 10px;
  flex-wrap: nowrap;
  min-width: 0;
}

.page-title {
  margin: 0;
  font-size: 1.4rem;
  font-weight: 700;
  letter-spacing: -0.02em;
  white-space: nowrap;
  flex-shrink: 0;
}

.page-subtitle {
  font-size: 0.85rem;
  color: var(--text-muted);
  white-space: nowrap;
  flex-shrink: 0;
}

.search-wrap {
  position: relative;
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

.filter-chip--active {
  background: var(--accent-primary);
  color: var(--text-on-accent);
  border-color: var(--accent-primary);
  font-weight: 600;
}

.chip-count {
  font-size: 0.72rem;
  opacity: 0.82;
}

.tasks-sections {
  display: flex;
  flex-direction: column;
  gap: 16px;
  margin-top: 4px;
}

.task-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.group-header {
  display: flex;
  align-items: center;
  gap: 8px;
}

.group-title {
  margin: 0;
  font-size: 0.88rem;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--text-muted);
  white-space: nowrap;
}

.group-count {
  padding: 1px 7px;
  border-radius: var(--radius-full);
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
  font-size: 0.74rem;
  font-weight: 600;
}

.task-cards {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.task-card {
  padding: 12px 14px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
}

.task-check-wrap {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  cursor: pointer;
}

.task-checkbox {
  margin-top: 3px;
  width: 17px;
  height: 17px;
  flex-shrink: 0;
  accent-color: var(--status-success);
}

.task-body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.task-text {
  font-size: 0.94rem;
  line-height: 1.38;
  color: var(--text-primary);
}

.task-text--done {
  text-decoration: line-through;
  color: var(--text-muted);
}

.task-meta-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.task-due,
.task-space {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 7px;
  border-radius: var(--radius-full);
  font-size: 0.72rem;
  font-weight: 500;
  white-space: nowrap;
}

.task-due {
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
}

.task-due--overdue {
  background: var(--status-danger-soft);
  color: var(--status-danger);
  font-weight: 600;
}

.task-space {
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
}

.task-source-link {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  max-width: 100%;
  padding: 2px 8px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  color: var(--text-secondary);
  font-size: 0.74rem;
  font-weight: 500;
  text-decoration: none;
  transition: border-color 0.15s ease, color 0.15s ease;
}

.task-source-link:hover {
  border-color: var(--accent-primary);
  color: var(--accent-primary-text);
}

.task-source-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 240px;
}

.empty-state {
  padding: 44px 20px;
  text-align: center;
  border-radius: var(--radius-lg);
  border: 1px dashed var(--border-strong);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
}

.empty-icon {
  color: var(--text-muted);
}

.empty-title {
  margin: 0;
  font-weight: 600;
}

.empty-subtitle {
  margin: 0;
  font-size: 0.88rem;
  color: var(--text-secondary);
}

@media (min-width: 960px) {
  .tasks-page {
    padding: 24px;
    gap: 14px;
  }
}
</style>
