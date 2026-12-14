<script setup lang="ts">
import { computed, onUnmounted, ref, shallowRef, watch } from 'vue'
import { useRoute } from 'vue-router'
import { Loader2, Users } from 'lucide-vue-next'
import InboxFilters, {
  type DueFilter,
  type KindFilter,
  type SyncStatusFilter,
  type TaskFilter
} from '@/components/inbox/InboxFilters.vue'
import NoteCard from '@/components/inbox/NoteCard.vue'
import NoteDetailPanel from '@/components/inbox/NoteDetailPanel.vue'
import { useNotesStore } from '@/stores/notesStore'
import { useSpacesStore } from '@/stores/spacesStore'
import type { NoteKind } from '@/types/note'
import { pluralizeNotes, resolveNoteKind } from '@/utils/formatters'

const route = useRoute()
const store = useNotesStore()
const spacesStore = useSpacesStore()

const search = shallowRef('')
const kindFilter = shallowRef<KindFilter>('all')
const dueFilter = shallowRef<DueFilter>('all')
const taskFilter = shallowRef<TaskFilter>('all')
const syncFilter = shallowRef<SyncStatusFilter>('all')
const tagFilter = shallowRef<string | null>(null)
const spaceFilter = shallowRef<'all' | 'personal' | string>('all')
const selectedId = shallowRef<string | null>(null)
const mobileDetailOpen = shallowRef(false)

const semanticHitRanks = ref<Map<string, number>>(new Map())
let semanticSearchTimer: ReturnType<typeof setTimeout> | null = null

const hasActiveFilters = computed(() =>
  Boolean(
    search.value.trim() ||
      kindFilter.value !== 'all' ||
      dueFilter.value !== 'all' ||
      taskFilter.value !== 'all' ||
      syncFilter.value !== 'all' ||
      tagFilter.value ||
      spaceFilter.value !== 'all'
  )
)

const spaceScopedNotes = computed(() =>
  store.sortedNotes.filter((note) => {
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

const kindCounts = computed<Record<NoteKind, number>>(() => {
  const counts: Record<NoteKind, number> = { task: 0, idea: 0, event: 0, note: 0 }
  for (const note of spaceScopedNotes.value) {
    counts[resolveNoteKind(note)] += 1
  }
  return counts
})

const inProgressCount = computed(
  () => spaceScopedNotes.value.filter((n) => n.action_items.some((a) => !a.done)).length
)

const pendingSyncCount = computed(
  () =>
    spaceScopedNotes.value.filter((n) =>
      ['pending_sync', 'uploading', 'queued', 'transcribed'].includes(n.status)
    ).length
)

const failedCount = computed(
  () => spaceScopedNotes.value.filter((n) => n.status === 'failed').length
)

const withDueCount = computed(
  () => spaceScopedNotes.value.filter((n) => Boolean(n.due_at)).length
)

const withoutDueCount = computed(
  () => spaceScopedNotes.value.filter((n) => !n.due_at).length
)

function resetFilters() {
  search.value = ''
  kindFilter.value = 'all'
  dueFilter.value = 'all'
  taskFilter.value = 'all'
  syncFilter.value = 'all'
  tagFilter.value = null
  spaceFilter.value = 'all'
  semanticHitRanks.value = new Map()
}

watch([search, spaceFilter], ([qRaw, spaceVal]) => {
  if (semanticSearchTimer !== null) {
    clearTimeout(semanticSearchTimer)
    semanticSearchTimer = null
  }
  const trimmed = qRaw.trim()
  if (trimmed.length < 3 || store.isOffline) {
    semanticHitRanks.value = new Map()
    return
  }
  semanticSearchTimer = setTimeout(async () => {
    const hits = await store.searchNotesSemantic(trimmed, spaceVal)
    if (search.value.trim() !== trimmed) return
    if (!hits) {
      semanticHitRanks.value = new Map()
      return
    }
    const next = new Map<string, number>()
    hits.forEach((n, idx) => next.set(n.id, idx))
    semanticHitRanks.value = next
  }, 320)
})

const filteredNotes = computed(() => {
  const q = search.value.trim().toLowerCase()
  const ranks = semanticHitRanks.value
  const base = spaceScopedNotes.value.filter((note) => {
    if (kindFilter.value !== 'all' && resolveNoteKind(note) !== kindFilter.value) {
      return false
    }
    if (dueFilter.value === 'with_due' && !note.due_at) {
      return false
    }
    if (dueFilter.value === 'without_due' && note.due_at) {
      return false
    }
    if (taskFilter.value === 'in_progress') {
      if (!note.action_items.some((a) => !a.done)) return false
    } else if (taskFilter.value === 'done') {
      if (note.action_items.length > 0) {
        if (!note.action_items.every((a) => a.done)) return false
      } else if (note.status !== 'structured') {
        return false
      }
    }

    if (syncFilter.value === 'failed' && note.status !== 'failed') return false
    if (
      syncFilter.value === 'pending' &&
      !['pending_sync', 'uploading', 'queued', 'transcribed'].includes(note.status)
    ) {
      return false
    }

    if (tagFilter.value && !note.tags.includes(tagFilter.value)) return false

    if (q) {
      if (ranks.has(note.id)) return true
      const hay = [
        note.title,
        note.summary,
        note.raw_transcript ?? '',
        note.space_name ?? '',
        ...note.tags,
        ...note.action_items.map((a) => a.text)
      ]
        .join(' ')
        .toLowerCase()
      if (!hay.includes(q)) return false
    }
    return true
  })

  if (q && ranks.size > 0) {
    return [...base].sort((a, b) => {
      const ra = ranks.get(a.id) ?? Number.MAX_SAFE_INTEGER
      const rb = ranks.get(b.id) ?? Number.MAX_SAFE_INTEGER
      return ra - rb
    })
  }
  if (dueFilter.value === 'with_due') {
    return [...base].sort((a, b) => {
      const ta = a.due_at ? new Date(a.due_at).getTime() : Number.MAX_SAFE_INTEGER
      const tb = b.due_at ? new Date(b.due_at).getTime() : Number.MAX_SAFE_INTEGER
      return ta - tb
    })
  }
  return base
})

const selectedNote = computed(() => {
  if (filteredNotes.value.length === 0) return null
  return (
    filteredNotes.value.find((n) => n.id === selectedId.value) ??
    filteredNotes.value[0]
  )
})

const isMobileSheetVisible = computed(() => mobileDetailOpen.value && Boolean(selectedNote.value))

watch(isMobileSheetVisible, (open) => {
  if (typeof document !== 'undefined') {
    document.body.style.overflow = open ? 'hidden' : ''
  }
})

onUnmounted(() => {
  if (semanticSearchTimer !== null) {
    clearTimeout(semanticSearchTimer)
  }
  if (typeof document !== 'undefined') {
    document.body.style.overflow = ''
  }
})

watch(
  () => route.query.note,
  (noteId) => {
    if (typeof noteId === 'string' && noteId) {
      selectedId.value = noteId
      mobileDetailOpen.value = true
    }
  },
  { immediate: true }
)

watch(
  () => route.query.tag,
  (tag) => {
    if (typeof tag === 'string' && tag) {
      tagFilter.value = tag
    }
  },
  { immediate: true }
)

function handleSelect(noteId: string) {
  selectedId.value = noteId
  mobileDetailOpen.value = true
}

function openNoteFromSource(noteId: string) {
  const visible = filteredNotes.value.some((n) => n.id === noteId)
  if (!visible) {
    resetFilters()
  }
  selectedId.value = noteId
  mobileDetailOpen.value = true
}

function handleDelete(noteId: string) {
  store.deleteNote(noteId)
  mobileDetailOpen.value = false
  if (selectedId.value === noteId) {
    selectedId.value = null
  }
}
</script>

<template>
  <main class="inbox-page">
    <div class="inbox-header">
      <div class="inbox-title-row">
        <h1 class="page-title">Полочки</h1>
        <span class="page-subtitle">
          {{ filteredNotes.length }} {{ pluralizeNotes(filteredNotes.length) }}
        </span>
      </div>
      <div v-if="store.isInitialLoading" class="header-actions">
        <span class="loading-pill">
          <Loader2 :size="14" class="spin-icon" />
          <span>Загрузка…</span>
        </span>
      </div>
    </div>

    <div
      v-if="spacesStore.spaces.length > 0"
      class="space-tabs-wrap"
    >
      <div
        class="space-tabs"
        role="tablist"
        aria-label="Фильтр по пространствам"
      >
        <button
          type="button"
          class="space-tab"
          :class="{ 'space-tab--active': spaceFilter === 'all' }"
          @click="spaceFilter = 'all'"
        >
          Все
        </button>
        <button
          type="button"
          class="space-tab"
          :class="{ 'space-tab--active': spaceFilter === 'personal' }"
          @click="spaceFilter = 'personal'"
        >
          Личное
        </button>
        <button
          v-for="space in spacesStore.spaces"
          :key="space.id"
          type="button"
          class="space-tab"
          :class="{ 'space-tab--active': spaceFilter === space.id }"
          @click="spaceFilter = space.id"
        >
          <Users :size="13" />
          <span>{{ space.name }}</span>
        </button>
      </div>
    </div>

    <InboxFilters
      v-model:search="search"
      v-model:kind-filter="kindFilter"
      v-model:due-filter="dueFilter"
      v-model:task-filter="taskFilter"
      v-model:sync-filter="syncFilter"
      v-model:tag-filter="tagFilter"
      :kind-counts="kindCounts"
      :with-due-count="withDueCount"
      :without-due-count="withoutDueCount"
      :available-tags="store.allTags"
      :in-progress-count="inProgressCount"
      :pending-count="pendingSyncCount"
      :failed-count="failedCount"
    />

    <div v-if="store.isInitialLoading && filteredNotes.length === 0" class="empty-state">
      <Loader2 :size="22" class="spin-icon" />
      <p class="empty-title">Загружаем заметки…</p>
    </div>

    <div v-else-if="filteredNotes.length === 0" class="empty-state">
      <p class="empty-title">Ничего не найдено</p>
      <p class="empty-subtitle">
        {{
          hasActiveFilters
            ? 'Попробуйте сбросить фильтры или изменить запрос.'
            : 'Запишите первую голосовую или текстовую мысль.'
        }}
      </p>
      <button
        v-if="hasActiveFilters"
        type="button"
        class="empty-reset-btn"
        @click="resetFilters"
      >
        Сбросить фильтры
      </button>
    </div>

    <div v-else class="inbox-split">
      <div class="notes-list">
        <NoteCard
          v-for="note in filteredNotes"
          :key="note.id"
          :note="note"
          :selected="selectedNote?.id === note.id"
          @select="handleSelect"
        />
      </div>

      <div v-if="selectedNote" class="detail-desktop">
        <NoteDetailPanel
          :note="selectedNote"
          :processing-step="store.processingSteps[selectedNote.id] ?? null"
          :resolve-audio="store.getPlayableAudioUrl"
          @toggle-action="store.toggleActionItem"
          @add-action="store.addActionItem"
          @append="store.appendToNote"
          @update-note="store.updateNoteFields"
          @transcribe="store.transcribeNote"
          @structure="store.structureNote"
          @reprocess="store.reprocessNote"
          @delete="handleDelete"
          @select-note="openNoteFromSource"
        />
      </div>
    </div>

    <Teleport to="body">
      <div
        v-if="isMobileSheetVisible && selectedNote"
        class="mobile-sheet-backdrop"
        @click.self="mobileDetailOpen = false"
      >
        <div class="mobile-sheet" role="dialog" aria-modal="true" :aria-label="selectedNote.title">
          <NoteDetailPanel
            :note="selectedNote"
            :processing-step="store.processingSteps[selectedNote.id] ?? null"
            :resolve-audio="store.getPlayableAudioUrl"
            show-close
            @close="mobileDetailOpen = false"
            @toggle-action="store.toggleActionItem"
            @add-action="store.addActionItem"
            @append="store.appendToNote"
            @update-note="store.updateNoteFields"
            @transcribe="store.transcribeNote"
            @structure="store.structureNote"
            @reprocess="store.reprocessNote"
            @delete="handleDelete"
            @select-note="openNoteFromSource"
          />
        </div>
      </div>
    </Teleport>
  </main>
</template>

<style scoped>
.inbox-page {
  max-width: 1200px;
  margin: 0 auto;
  padding: 14px 16px 32px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.inbox-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.inbox-title-row {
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

.loading-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border-radius: var(--radius-full);
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
  font-size: 0.8rem;
  white-space: nowrap;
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
  scroll-padding-inline: 16px;
  -webkit-mask-image: linear-gradient(to right, #000 0%, #000 calc(100% - 20px), transparent 100%);
  mask-image: linear-gradient(to right, #000 0%, #000 calc(100% - 20px), transparent 100%);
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

.inbox-split {
  display: grid;
  grid-template-columns: 1fr;
  gap: 18px;
  align-items: start;
}

.notes-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.detail-desktop {
  display: none;
}

.empty-state {
  padding: 48px 20px;
  text-align: center;
  border-radius: var(--radius-lg);
  border: 1px dashed var(--border-strong);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
}

.empty-title {
  margin: 0;
  font-weight: 600;
}

.empty-subtitle {
  margin: 0;
  font-size: 0.9rem;
  color: var(--text-secondary);
}

.empty-reset-btn {
  margin-top: 8px;
  padding: 7px 14px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-primary);
  font-size: 0.85rem;
  font-weight: 500;
}

.empty-reset-btn:hover {
  background: var(--bg-surface-hover);
}

.mobile-sheet-backdrop {
  position: fixed;
  inset: 0;
  z-index: 70;
  background: rgba(9, 12, 16, 0.62);
  backdrop-filter: blur(4px);
  display: flex;
  align-items: flex-end;
  padding: calc(12px + var(--safe-top)) 10px calc(12px + var(--safe-bottom));
}

.mobile-sheet {
  width: 100%;
  max-height: calc(100dvh - 24px - var(--safe-top) - var(--safe-bottom));
  overflow-y: auto;
  -webkit-overflow-scrolling: touch;
  overscroll-behavior: contain;
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-md);
}

.spin-icon {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

@media (min-width: 960px) {
  .inbox-page {
    padding: 24px;
    gap: 14px;
  }

  .inbox-split {
    grid-template-columns: minmax(340px, 430px) 1fr;
  }

  .detail-desktop {
    display: block;
    position: sticky;
    top: 76px;
  }

  .mobile-sheet-backdrop {
    display: none;
  }
}
</style>
