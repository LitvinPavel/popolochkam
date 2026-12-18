<script setup lang="ts">
import { computed, ref, shallowRef } from 'vue'
import { RouterLink } from 'vue-router'
import {
  Calendar,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  ChevronUp,
  Clock,
  GitMerge,
  Users
} from 'lucide-vue-next'
import { useNotesStore } from '@/stores/notesStore'
import { useSpacesStore } from '@/stores/spacesStore'
import type { ActionItem, Note } from '@/types/note'
import { formatDueAt, formatRecordedAt, isDueOverdue, resolveNoteKind } from '@/utils/formatters'

type TasksFilter = 'active' | 'due' | 'done'

const store = useNotesStore()
const spacesStore = useSpacesStore()

const activeFilter = shallowRef<TasksFilter>('active')
const spaceFilter = shallowRef<'all' | 'personal' | string>('all')
const completedExpanded = shallowRef(false)

const recentlyCompletedItems = ref<Set<string>>(new Set())
const recentlyCompletedNotes = ref<Set<string>>(new Set())

function itemKey(noteId: string, itemId: string): string {
  return `${noteId}:${itemId}`
}

function clearRecentlyCompleted() {
  recentlyCompletedItems.value = new Set()
  recentlyCompletedNotes.value = new Set()
}

function setFilter(filter: TasksFilter) {
  if (activeFilter.value !== filter) {
    activeFilter.value = filter
    clearRecentlyCompleted()
  }
}

function isNoteDone(note: Note): boolean {
  if (note.action_items.length === 0) return false
  return note.action_items.every((a) => a.done)
}

function isChecklist(note: Note): boolean {
  return note.action_items.length >= 2
}

const scopedTaskNotes = computed(() =>
  store.sortedNotes.filter((note) => {
    if (note.status !== 'structured') return false
    if (resolveNoteKind(note) !== 'task') return false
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

const counts = computed(() => {
  let active = 0
  let due = 0
  let done = 0
  for (const note of scopedTaskNotes.value) {
    const finished = isNoteDone(note)
    if (finished) {
      done += 1
    } else {
      active += 1
      if (note.due_at) due += 1
    }
  }
  return { active, due, done }
})

const visibleNotes = computed(() => {
  const list = scopedTaskNotes.value.filter((note) => {
    const finished = isNoteDone(note)
    const keptRecent = recentlyCompletedNotes.value.has(note.id)

    if (activeFilter.value === 'done') {
      return finished
    }
    if (activeFilter.value === 'due') {
      return Boolean(note.due_at) && (!finished || keptRecent)
    }
    return !finished || keptRecent
  })

  if (activeFilter.value === 'due') {
    return [...list].sort((a, b) => {
      const ta = a.due_at ? new Date(a.due_at).getTime() : Number.MAX_SAFE_INTEGER
      const tb = b.due_at ? new Date(b.due_at).getTime() : Number.MAX_SAFE_INTEGER
      return ta - tb
    })
  }
  return list
})

const completedSpoilerNotes = computed(() => {
  if (activeFilter.value === 'done') return []
  return scopedTaskNotes.value.filter((note) => {
    if (!isNoteDone(note)) return false
    if (recentlyCompletedNotes.value.has(note.id)) return false
    if (activeFilter.value === 'due' && !note.due_at) return false
    return true
  })
})

function visibleChecklistItems(note: Note): ActionItem[] {
  if (activeFilter.value === 'done') return note.action_items
  return note.action_items.filter(
    (item) => !item.done || recentlyCompletedItems.value.has(itemKey(note.id, item.id))
  )
}

function toggleSingleNote(note: Note) {
  if (note.action_items.length === 0) {
    void store.updateNoteFields(note.id, {
      action_items: [
        {
          id: `a-${Date.now().toString(36)}`,
          text: note.title || 'Выполнить',
          done: true
        }
      ]
    })
    recentlyCompletedNotes.value = new Set([...recentlyCompletedNotes.value, note.id])
    return
  }

  const first = note.action_items[0]
  if (!first) return
  const willBeDone = !first.done
  store.toggleActionItem(note.id, first.id)

  const nextNotes = new Set(recentlyCompletedNotes.value)
  if (willBeDone) {
    nextNotes.add(note.id)
  } else {
    nextNotes.delete(note.id)
  }
  recentlyCompletedNotes.value = nextNotes
}

function toggleChecklistItem(note: Note, item: ActionItem) {
  const key = itemKey(note.id, item.id)
  const willBeDone = !item.done
  store.toggleActionItem(note.id, item.id)

  const nextItems = new Set(recentlyCompletedItems.value)
  if (willBeDone) {
    nextItems.add(key)
  } else {
    nextItems.delete(key)
  }
  recentlyCompletedItems.value = nextItems

  const nextNotes = new Set(recentlyCompletedNotes.value)
  if (isNoteDone(note)) {
    nextNotes.add(note.id)
  } else {
    nextNotes.delete(note.id)
  }
  recentlyCompletedNotes.value = nextNotes
}

function formatDue(note: Note): { label: string; overdue: boolean } | null {
  if (!note.due_at) return null
  const label = formatDueAt(note.due_at) || formatRecordedAt(note.due_at)
  const overdue = !isNoteDone(note) && isDueOverdue(note.due_at)
  return { label, overdue }
}
</script>

<template>
  <main class="tasks-page">
    <div class="tasks-header">
      <div class="tasks-title-row">
        <h1 class="page-title">Дела</h1>
        <span class="page-subtitle">{{ counts.active }} активных</span>
      </div>

      <button
        v-if="recentlyCompletedNotes.size > 0 || recentlyCompletedItems.size > 0"
        type="button"
        class="hide-done-btn"
        @click="clearRecentlyCompleted"
      >
        Убрать
      </button>
    </div>

    <div class="controls-bar">
      <div class="filter-tabs" role="tablist" aria-label="Фильтр дел">
        <button
          type="button"
          class="filter-chip"
          :class="{ 'filter-chip--active': activeFilter === 'active' }"
          @click="setFilter('active')"
        >
          <span>Активные</span>
          <span v-if="counts.active > 0" class="chip-count">{{ counts.active }}</span>
        </button>
        <button
          type="button"
          class="filter-chip"
          :class="{ 'filter-chip--active': activeFilter === 'due' }"
          @click="setFilter('due')"
        >
          <span>Со сроком</span>
          <span v-if="counts.due > 0" class="chip-count">{{ counts.due }}</span>
        </button>
        <button
          type="button"
          class="filter-chip"
          :class="{ 'filter-chip--active': activeFilter === 'done' }"
          @click="setFilter('done')"
        >
          <span>Выполненные</span>
          <span v-if="counts.done > 0" class="chip-count">{{ counts.done }}</span>
        </button>
      </div>

      <div v-if="spacesStore.spaces.length > 0" class="space-tabs" role="group" aria-label="Пространства">
        <button
          type="button"
          class="space-chip"
          :class="{ 'space-chip--active': spaceFilter === 'all' }"
          @click="spaceFilter = 'all'"
        >
          Все
        </button>
        <button
          type="button"
          class="space-chip"
          :class="{ 'space-chip--active': spaceFilter === 'personal' }"
          @click="spaceFilter = 'personal'"
        >
          Личное
        </button>
        <button
          v-for="space in spacesStore.spaces"
          :key="space.id"
          type="button"
          class="space-chip"
          :class="{ 'space-chip--active': spaceFilter === space.id }"
          @click="spaceFilter = space.id"
        >
          <Users :size="12" />
          <span>{{ space.name }}</span>
        </button>
      </div>
    </div>

    <div
      v-if="store.isInitialLoading && visibleNotes.length === 0 && completedSpoilerNotes.length === 0"
      class="tasks-list"
      aria-hidden="true"
    >
      <div v-for="idx in 4" :key="idx" class="skeleton-card">
        <span class="skeleton skeleton-line skeleton-line--lg" :style="{ width: idx % 2 === 0 ? '68%' : '54%' }" />
        <span class="skeleton skeleton-line" style="width: 38%" />
      </div>
    </div>

    <div v-else-if="visibleNotes.length === 0 && completedSpoilerNotes.length === 0" class="empty-state">
      <CheckCircle2 :size="26" class="empty-icon" />
      <p class="empty-title">
        {{
          activeFilter === 'done'
            ? 'Пока нет выполненных дел'
            : activeFilter === 'due'
              ? 'Нет дел с конкретным сроком'
              : 'Активных дел пока нет'
        }}
      </p>
      <p class="empty-subtitle">
        Надиктуйте дело или список — они сразу появятся здесь с чекбоксами.
      </p>
    </div>

    <div v-else class="tasks-list">
      <template v-for="note in visibleNotes" :key="note.id">
        <!-- Список (2+ пункта) -->
        <article v-if="isChecklist(note)" class="checklist-card">
          <div class="checklist-head">
            <RouterLink
              :to="{ name: 'task-detail', params: { id: note.id } }"
              class="checklist-title-link"
            >
              <span class="checklist-title">{{ note.title }}</span>
              <span class="checklist-progress">
                {{ note.action_items.filter((a) => a.done).length }}/{{ note.action_items.length }}
              </span>
            </RouterLink>

            <RouterLink
              :to="{ name: 'task-detail', params: { id: note.id } }"
              class="open-detail-btn"
              aria-label="Открыть заметку"
            >
              <ChevronRight :size="16" />
            </RouterLink>
          </div>

          <div v-if="formatDue(note) || note.space_name || note.merge_candidate_note_id" class="meta-row">
            <span
              v-if="formatDue(note)"
              class="due-pill"
              :class="{ 'due-pill--overdue': formatDue(note)?.overdue }"
            >
              <Clock v-if="formatDue(note)?.overdue" :size="11" />
              <Calendar v-else :size="11" />
              <span>{{ formatDue(note)?.label }}</span>
            </span>
            <span v-if="note.space_name" class="space-pill">
              <Users :size="11" />
              <span>{{ note.space_name }}</span>
            </span>
            <span v-if="note.merge_candidate_note_id" class="merge-pill">
              <GitMerge :size="11" />
              <span>Похожий список</span>
            </span>
          </div>

          <ul class="checklist-items">
            <li v-for="item in visibleChecklistItems(note)" :key="item.id" class="checklist-row">
              <label class="check-label">
                <input
                  type="checkbox"
                  class="task-checkbox"
                  :checked="item.done"
                  @change="toggleChecklistItem(note, item)"
                />
                <span class="check-text" :class="{ 'check-text--done': item.done }">
                  {{ item.text }}
                </span>
              </label>
            </li>
          </ul>
        </article>

        <!-- Разовое дело (0 или 1 пункт) -->
        <div v-else class="single-task-row">
          <label class="single-check-area">
            <input
              type="checkbox"
              class="task-checkbox"
              :checked="note.action_items[0]?.done ?? false"
              @change="toggleSingleNote(note)"
            />
            <span class="single-task-body">
              <span
                class="single-task-text"
                :class="{ 'check-text--done': note.action_items[0]?.done }"
              >
                {{ note.action_items[0]?.text || note.title }}
              </span>
              <span v-if="formatDue(note) || note.space_name" class="meta-row">
                <span
                  v-if="formatDue(note)"
                  class="due-pill"
                  :class="{ 'due-pill--overdue': formatDue(note)?.overdue }"
                >
                  <Clock v-if="formatDue(note)?.overdue" :size="11" />
                  <Calendar v-else :size="11" />
                  <span>{{ formatDue(note)?.label }}</span>
                </span>
                <span v-if="note.space_name" class="space-pill">
                  <Users :size="11" />
                  <span>{{ note.space_name }}</span>
                </span>
              </span>
            </span>
          </label>

          <RouterLink
            :to="{ name: 'task-detail', params: { id: note.id } }"
            class="open-detail-btn"
            aria-label="Открыть дело"
          >
            <ChevronRight :size="16" />
          </RouterLink>
        </div>
      </template>

      <!-- Свёрнутый спойлер выполненных дел -->
      <section v-if="completedSpoilerNotes.length > 0" class="completed-spoiler">
        <button
          type="button"
          class="spoiler-toggle"
          :aria-expanded="completedExpanded"
          @click="completedExpanded = !completedExpanded"
        >
          <span>Выполнено ({{ completedSpoilerNotes.length }})</span>
          <ChevronUp v-if="completedExpanded" :size="16" />
          <ChevronDown v-else :size="16" />
        </button>

        <div v-if="completedExpanded" class="spoiler-body">
          <template v-for="note in completedSpoilerNotes" :key="note.id">
            <article v-if="isChecklist(note)" class="checklist-card checklist-card--done">
              <div class="checklist-head">
                <RouterLink
                  :to="{ name: 'task-detail', params: { id: note.id } }"
                  class="checklist-title-link"
                >
                  <span class="checklist-title check-text--done">{{ note.title }}</span>
                  <span class="checklist-progress">
                    {{ note.action_items.length }}/{{ note.action_items.length }}
                  </span>
                </RouterLink>
                <RouterLink
                  :to="{ name: 'task-detail', params: { id: note.id } }"
                  class="open-detail-btn"
                  aria-label="Открыть список"
                >
                  <ChevronRight :size="16" />
                </RouterLink>
              </div>
              <ul class="checklist-items">
                <li v-for="item in note.action_items" :key="item.id" class="checklist-row">
                  <label class="check-label">
                    <input
                      type="checkbox"
                      class="task-checkbox"
                      :checked="item.done"
                      @change="toggleChecklistItem(note, item)"
                    />
                    <span class="check-text check-text--done">{{ item.text }}</span>
                  </label>
                </li>
              </ul>
            </article>

            <div v-else class="single-task-row single-task-row--done">
              <label class="single-check-area">
                <input
                  type="checkbox"
                  class="task-checkbox"
                  :checked="note.action_items[0]?.done ?? true"
                  @change="toggleSingleNote(note)"
                />
                <span class="single-task-body">
                  <span class="single-task-text check-text--done">
                    {{ note.action_items[0]?.text || note.title }}
                  </span>
                </span>
              </label>
              <RouterLink
                :to="{ name: 'task-detail', params: { id: note.id } }"
                class="open-detail-btn"
                aria-label="Открыть дело"
              >
                <ChevronRight :size="16" />
              </RouterLink>
            </div>
          </template>
        </div>
      </section>
    </div>
  </main>
</template>

<style scoped>
.tasks-page {
  max-width: 820px;
  margin: 0 auto;
  padding: 14px 16px 48px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.tasks-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.tasks-title-row {
  display: flex;
  align-items: baseline;
  gap: 10px;
  min-width: 0;
}

.page-title {
  margin: 0;
  font-size: 1.5rem;
  font-weight: 700;
  letter-spacing: -0.02em;
  white-space: nowrap;
}

.page-subtitle {
  font-size: 0.9rem;
  color: var(--text-muted);
  white-space: nowrap;
}

.hide-done-btn {
  padding: 4px 10px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 0.76rem;
  font-weight: 500;
  white-space: nowrap;
}

.controls-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  overflow-x: auto;
  scrollbar-width: none;
  padding-bottom: 2px;
}

.controls-bar::-webkit-scrollbar {
  display: none;
}

.filter-tabs,
.space-tabs {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.space-tabs {
  padding-left: 8px;
  border-left: 1px solid var(--border-subtle);
}

.filter-chip,
.space-chip {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 14px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 0.88rem;
  font-weight: 500;
  white-space: nowrap;
  transition: border-color 0.15s ease, background-color 0.15s ease, color 0.15s ease;
}

.filter-chip--active {
  background: var(--accent-primary);
  color: var(--text-on-accent);
  border-color: var(--accent-primary);
  font-weight: 600;
}

.space-chip--active {
  border-color: var(--accent-primary);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-weight: 600;
}

.chip-count {
  font-size: 0.72rem;
  opacity: 0.85;
}

.tasks-list {
  display: flex;
  flex-direction: column;
  gap: 9px;
}

.single-task-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 14px 16px;
  border-radius: 20px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.single-task-row--done {
  opacity: 0.78;
}

.single-check-area {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: flex-start;
  gap: 10px;
  cursor: pointer;
}

.single-task-body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.single-task-text {
  font-size: 1.02rem;
  line-height: 1.45;
  color: var(--text-primary);
}

.checklist-card {
  padding: 14px 16px;
  border-radius: 20px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  display: flex;
  flex-direction: column;
  gap: 10px;
  transition: border-color 0.15s ease;
}

.checklist-card--done {
  opacity: 0.78;
}

.checklist-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.checklist-title-link {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 8px;
  text-decoration: none;
  color: var(--text-primary);
}

.checklist-title {
  font-size: 1.02rem;
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.checklist-progress {
  flex-shrink: 0;
  padding: 1px 7px;
  border-radius: var(--radius-full);
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
  font-size: 0.74rem;
  font-weight: 600;
  white-space: nowrap;
}

.open-detail-btn {
  flex-shrink: 0;
  width: 28px;
  height: 28px;
  border-radius: var(--radius-full);
  color: var(--text-muted);
  display: grid;
  place-items: center;
  text-decoration: none;
}

.open-detail-btn:hover {
  background: var(--bg-surface-hover);
  color: var(--text-primary);
}

.meta-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.due-pill,
.space-pill,
.merge-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 7px;
  border-radius: var(--radius-full);
  font-size: 0.72rem;
  font-weight: 600;
  white-space: nowrap;
}

.due-pill {
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
}

.due-pill--overdue {
  background: var(--status-danger-soft);
  color: var(--status-danger);
}

.space-pill {
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
}

.merge-pill {
  background: var(--status-warning-soft);
  color: var(--status-warning);
}

.checklist-items {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.checklist-row {
  display: flex;
  align-items: center;
}

.check-label {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  cursor: pointer;
  width: 100%;
}

.task-checkbox {
  margin-top: 2px;
  width: 20px;
  height: 20px;
  flex-shrink: 0;
  accent-color: var(--status-success);
}

.check-text {
  font-size: 1rem;
  line-height: 1.45;
  color: var(--text-primary);
}

.check-text--done {
  text-decoration: line-through;
  color: var(--text-muted);
}

.completed-spoiler {
  margin-top: 6px;
  border-top: 1px solid var(--border-subtle);
  padding-top: 8px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.spoiler-toggle {
  display: inline-flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  padding: 6px 4px;
  border: none;
  background: transparent;
  color: var(--text-secondary);
  font-size: 0.9rem;
  font-weight: 600;
}

.spoiler-body {
  display: flex;
  flex-direction: column;
  gap: 8px;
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
  font-size: 0.94rem;
  color: var(--text-secondary);
}

@media (min-width: 960px) {
  .tasks-page {
    padding: 24px;
    gap: 14px;
  }
}
</style>
