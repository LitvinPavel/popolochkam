<script setup lang="ts">
import { computed, shallowRef, watch } from 'vue'
import { useRoute } from 'vue-router'
import InboxFilters, { type StatusFilter } from '@/components/inbox/InboxFilters.vue'
import NoteCard from '@/components/inbox/NoteCard.vue'
import NoteDetailPanel from '@/components/inbox/NoteDetailPanel.vue'
import type { RecordedAudio } from '@/services/audio/RecorderService'
import { useNotesStore } from '@/stores/notesStore'
import { useSpacesStore } from '@/stores/spacesStore'
import { pluralizeNotes } from '@/utils/formatters'

const route = useRoute()
const store = useNotesStore()
const spacesStore = useSpacesStore()

const search = shallowRef('')
const statusFilter = shallowRef<StatusFilter>('all')
const tagFilter = shallowRef<string | null>(null)
const spaceFilter = shallowRef<string>('all')
const selectedId = shallowRef<string | null>(null)
const mobileDetailOpen = shallowRef(false)

const hasActiveFilters = computed(() =>
  Boolean(
    search.value.trim() ||
      statusFilter.value !== 'all' ||
      tagFilter.value ||
      spaceFilter.value !== 'all'
  )
)

const failedCount = computed(
  () => store.sortedNotes.filter((n) => n.status === 'failed').length
)

function resetFilters() {
  search.value = ''
  statusFilter.value = 'all'
  tagFilter.value = null
  spaceFilter.value = 'all'
}

const filteredNotes = computed(() => {
  const q = search.value.trim().toLowerCase()
  return store.sortedNotes.filter((note) => {
    if (spaceFilter.value === 'personal' && note.space_id) return false
    if (
      spaceFilter.value !== 'all' &&
      spaceFilter.value !== 'personal' &&
      note.space_id !== spaceFilter.value
    ) {
      return false
    }
    if (statusFilter.value === 'structured' && note.status !== 'structured') return false
    if (statusFilter.value === 'failed' && note.status !== 'failed') return false
    if (
      statusFilter.value === 'pending' &&
      !['pending_sync', 'uploading', 'queued', 'transcribed'].includes(note.status)
    ) {
      return false
    }
    if (tagFilter.value && !note.tags.includes(tagFilter.value)) return false

    if (q) {
      const hay = [
        note.title,
        note.summary,
        note.raw_transcript ?? '',
        ...note.tags
      ]
        .join(' ')
        .toLowerCase()
      if (!hay.includes(q)) return false
    }
    return true
  })
})

const selectedNote = computed(() => {
  if (filteredNotes.value.length === 0) return null
  return (
    filteredNotes.value.find((n) => n.id === selectedId.value) ??
    filteredNotes.value[0]
  )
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

function handleSelect(noteId: string) {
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

async function handleAppendNote(
  noteId: string,
  payload: { text?: string; audio?: RecordedAudio }
) {
  await store.appendToNote(noteId, payload)
}
</script>

<template>
  <main class="inbox-page">
    <div class="inbox-header">
      <div>
        <h1 class="page-title">Полочки</h1>
        <p class="page-subtitle">
          {{ filteredNotes.length }} {{ pluralizeNotes(filteredNotes.length) }}
        </p>
      </div>
    </div>

    <InboxFilters
      v-model:search="search"
      v-model:status-filter="statusFilter"
      v-model:tag-filter="tagFilter"
      v-model:space-filter="spaceFilter"
      :spaces="spacesStore.spaces"
      :available-tags="store.allTags"
      :failed-count="failedCount"
    />

    <div v-if="filteredNotes.length === 0" class="empty-state">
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
          :spaces="spacesStore.spaces"
          :processing-step="store.processingSteps[selectedNote.id] ?? null"
          :resolve-audio="store.getPlayableAudioUrl"
          :load-activity="store.fetchNoteActivity"
          @toggle-action="store.toggleActionItem"
          @add-action="store.addActionItem"
          @append-note="handleAppendNote"
          @refresh-note="store.refreshSingleNote"
          @update-note="store.updateNoteFields"
          @transcribe="store.transcribeNote"
          @structure="store.structureNote"
          @reprocess="store.reprocessNote"
          @delete="handleDelete"
        />
      </div>
    </div>

    <div
      v-if="mobileDetailOpen && selectedNote"
      class="mobile-sheet-backdrop"
      @click.self="mobileDetailOpen = false"
    >
      <div class="mobile-sheet">
        <NoteDetailPanel
          :note="selectedNote"
          :spaces="spacesStore.spaces"
          :processing-step="store.processingSteps[selectedNote.id] ?? null"
          :resolve-audio="store.getPlayableAudioUrl"
          :load-activity="store.fetchNoteActivity"
          show-close
          @close="mobileDetailOpen = false"
          @toggle-action="store.toggleActionItem"
          @add-action="store.addActionItem"
          @append-note="handleAppendNote"
          @refresh-note="store.refreshSingleNote"
          @update-note="store.updateNoteFields"
          @transcribe="store.transcribeNote"
          @structure="store.structureNote"
          @reprocess="store.reprocessNote"
          @delete="handleDelete"
        />
      </div>
    </div>
  </main>
</template>

<style scoped>
.inbox-page {
  max-width: 1200px;
  margin: 0 auto;
  padding: 20px 16px 32px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.inbox-header {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
}

.page-title {
  margin: 0;
  font-size: 1.5rem;
  font-weight: 700;
  letter-spacing: -0.02em;
}

.page-subtitle {
  margin: 2px 0 0;
  font-size: 0.875rem;
  color: var(--text-muted);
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
  z-index: 40;
  background: rgba(0, 0, 0, 0.45);
  display: flex;
  align-items: flex-end;
  padding: 12px 10px calc(12px + var(--safe-bottom));
}

.mobile-sheet {
  width: 100%;
  max-height: 86dvh;
  overflow-y: auto;
  border-radius: var(--radius-lg);
}

@media (min-width: 960px) {
  .inbox-page {
    padding: 24px;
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
