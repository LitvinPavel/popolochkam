<script setup lang="ts">
import { computed, onUnmounted, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Hash, Search, Users, X } from 'lucide-vue-next'
import NoteCard from '@/components/inbox/NoteCard.vue'
import NoteDetailPanel from '@/components/inbox/NoteDetailPanel.vue'
import { useNotesStore } from '@/stores/notesStore'
import { useSpacesStore } from '@/stores/spacesStore'
import { resolveNoteKind } from '@/utils/formatters'

const route = useRoute()
const router = useRouter()
const store = useNotesStore()
const spacesStore = useSpacesStore()

const search = shallowRef('')
const tagFilter = shallowRef<string | null>(null)
const tagsOpen = shallowRef(false)
const spaceFilter = shallowRef<'all' | 'personal' | string>('all')
const selectedId = shallowRef<string | null>(null)

const semanticHitRanks = ref<Map<string, number>>(new Map())
let semanticSearchTimer: ReturnType<typeof setTimeout> | null = null

function isMobileViewport(): boolean {
  return typeof window !== 'undefined' && window.innerWidth < 960
}

function pluralizeIdeas(count: number): string {
  const abs = Math.abs(count) % 100
  const lastDigit = abs % 10
  if (abs >= 11 && abs <= 19) return 'идей'
  if (lastDigit === 1) return 'идея'
  if (lastDigit >= 2 && lastDigit <= 4) return 'идеи'
  return 'идей'
}

const hasActiveFilters = computed(() =>
  Boolean(search.value.trim() || tagFilter.value || spaceFilter.value !== 'all')
)

const ideaNotes = computed(() =>
  store.sortedNotes.filter((note) => {
    if (note.status !== 'structured') return false
    if (resolveNoteKind(note) !== 'idea') return false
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

const availableTags = computed(() => {
  const counts = new Map<string, number>()
  for (const note of ideaNotes.value) {
    for (const tag of note.tags) {
      counts.set(tag, (counts.get(tag) ?? 0) + 1)
    }
  }
  return [...counts.entries()]
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], 'ru'))
    .map(([tag]) => tag)
})

function resetFilters() {
  search.value = ''
  tagFilter.value = null
  tagsOpen.value = false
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
  const base = ideaNotes.value.filter((note) => {
    if (tagFilter.value && !note.tags.includes(tagFilter.value)) return false

    if (q) {
      if (ranks.has(note.id)) return true
      const hay = [
        note.title,
        note.summary,
        note.raw_transcript ?? '',
        note.space_name ?? '',
        ...note.tags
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
  return base
})

const selectedNote = computed(() => {
  if (filteredNotes.value.length === 0) return null
  return (
    filteredNotes.value.find((n) => n.id === selectedId.value) ??
    filteredNotes.value[0]
  )
})

onUnmounted(() => {
  if (semanticSearchTimer !== null) {
    clearTimeout(semanticSearchTimer)
  }
})

watch(
  () => route.query.note,
  (noteId) => {
    if (typeof noteId === 'string' && noteId) {
      if (isMobileViewport()) {
        void router.replace({ name: 'note-detail', params: { id: noteId } })
      } else {
        selectedId.value = noteId
      }
    }
  },
  { immediate: true }
)

watch(
  () => route.query.tag,
  (tag) => {
    if (typeof tag === 'string' && tag) {
      tagFilter.value = tag
      tagsOpen.value = true
    }
  },
  { immediate: true }
)

function handleSelect(noteId: string) {
  if (isMobileViewport()) {
    void router.push({ name: 'note-detail', params: { id: noteId } })
    return
  }
  selectedId.value = noteId
}

function openNoteFromSource(noteId: string) {
  const visible = filteredNotes.value.some((n) => n.id === noteId)
  if (!visible) {
    resetFilters()
  }
  if (isMobileViewport()) {
    void router.push({ name: 'note-detail', params: { id: noteId } })
    return
  }
  selectedId.value = noteId
}

function handleDelete(noteId: string) {
  store.deleteNote(noteId)
  if (selectedId.value === noteId) {
    selectedId.value = null
  }
}
</script>

<template>
  <main class="ideas-page">
    <div class="ideas-header">
      <div class="ideas-title-row">
        <h1 class="page-title">Идеи</h1>
        <span class="page-subtitle">
          {{ filteredNotes.length }} {{ pluralizeIdeas(filteredNotes.length) }}
        </span>
      </div>

    </div>

    <div v-if="spacesStore.spaces.length > 0" class="space-tabs-wrap">
      <div class="space-tabs" role="tablist" aria-label="Фильтр по пространствам">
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

    <div class="search-row">
      <div class="search-wrap">
        <Search :size="15" class="search-icon" />
        <input
          v-model="search"
          type="search"
          class="search-input"
          placeholder="Поиск по идеям и заметкам…"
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

      <button
        v-if="availableTags.length > 0"
        type="button"
        class="tags-toggle-btn"
        :class="{
          'tags-toggle-btn--active': tagsOpen || Boolean(tagFilter),
          'tags-toggle-btn--icon': !tagFilter
        }"
        :aria-expanded="tagsOpen"
        :aria-label="tagFilter ? `Тег: ${tagFilter}` : 'Теги'"
        :title="tagFilter ? `Тег: ${tagFilter}` : 'Теги'"
        @click="tagsOpen = !tagsOpen"
      >
        <Hash :size="17" />
        <span v-if="tagFilter">{{ tagFilter }}</span>
      </button>
    </div>

    <div v-if="(tagsOpen || tagFilter) && availableTags.length > 0" class="tags-strip-wrap">
      <div class="tags-strip">
        <button
          v-if="tagFilter"
          type="button"
          class="tag-chip tag-chip--reset"
          @click="tagFilter = null"
        >
          <X :size="12" />
          <span>Сбросить</span>
        </button>
        <button
          v-for="tag in availableTags"
          :key="tag"
          type="button"
          class="tag-chip"
          :class="{ 'tag-chip--active': tagFilter === tag }"
          @click="tagFilter = tagFilter === tag ? null : tag"
        >
          #{{ tag }}
        </button>
      </div>
    </div>

    <div v-if="store.isInitialLoading && filteredNotes.length === 0" class="ideas-split" aria-hidden="true">
      <div class="notes-list">
        <div v-for="idx in 4" :key="idx" class="skeleton-card">
          <span class="skeleton skeleton-line skeleton-line--lg" :style="{ width: idx % 2 === 0 ? '74%' : '60%' }" />
          <span class="skeleton skeleton-line" style="width: 92%" />
          <span class="skeleton skeleton-line" style="width: 48%" />
        </div>
      </div>
      <div class="detail-desktop">
        <div class="skeleton-card" style="padding: 20px; gap: 12px">
          <span class="skeleton skeleton-line skeleton-line--lg" style="width: 55%" />
          <span class="skeleton skeleton-line" style="width: 90%" />
          <span class="skeleton skeleton-line" style="width: 84%" />
          <span class="skeleton skeleton-line" style="width: 65%" />
        </div>
      </div>
    </div>

    <div v-else-if="filteredNotes.length === 0" class="empty-state">
      <p class="empty-title">Пока нет идей</p>
      <p class="empty-subtitle">
        {{
          hasActiveFilters
            ? 'Попробуйте сбросить поиск или фильтры.'
            : 'Запишите мысль, идею или справочную заметку — она появится здесь.'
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

    <div v-else class="ideas-split">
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
  </main>
</template>

<style scoped>
.ideas-page {
  max-width: 1200px;
  margin: 0 auto;
  padding: 14px 16px 48px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.ideas-header {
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

.ideas-title-row {
  display: flex;
  align-items: baseline;
  gap: 10px;
  flex-wrap: nowrap;
  min-width: 0;
}

.page-title {
  margin: 0;
  font-size: 1.5rem;
  font-weight: 700;
  letter-spacing: -0.02em;
  white-space: nowrap;
  flex-shrink: 0;
}

.page-subtitle {
  font-size: 0.92rem;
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

.space-tabs-wrap,
.tags-strip-wrap {
  position: relative;
  min-width: 0;
}

.space-tabs,
.tags-strip {
  display: flex;
  align-items: center;
  gap: 6px;
  overflow-x: auto;
  padding: 1px 16px 2px 0;
  scrollbar-width: none;
  -webkit-mask-image: linear-gradient(to right, #000 0%, #000 calc(100% - 20px), transparent 100%);
  mask-image: linear-gradient(to right, #000 0%, #000 calc(100% - 20px), transparent 100%);
}

.space-tabs::-webkit-scrollbar,
.tags-strip::-webkit-scrollbar {
  display: none;
}

.space-tab {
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
}

.space-tab--active {
  border-color: var(--accent-primary);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-weight: 600;
}

.search-row {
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
  left: 16px;
  color: var(--text-muted);
  pointer-events: none;
}

.search-input {
  width: 100%;
  min-height: 46px;
  padding: 0 38px 0 42px;
  border-radius: 28px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  font-size: 0.98rem;
  outline: none;
  transition: border-color 0.15s ease;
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

.tags-toggle-btn {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  height: 46px;
  padding: 0 15px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 0.88rem;
  font-weight: 500;
  white-space: nowrap;
  transition: border-color 0.15s ease, background-color 0.15s ease, color 0.15s ease;
}

.tags-toggle-btn--icon {
  width: 46px;
  padding: 0;
}

.tags-toggle-btn--active {
  border-color: var(--accent-primary);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-weight: 600;
}

.tag-chip {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 0.82rem;
  white-space: nowrap;
}

.tag-chip--active {
  border-color: var(--accent-primary);
  background: var(--accent-primary);
  color: var(--text-on-accent);
  font-weight: 600;
}

.tag-chip--reset {
  border-style: dashed;
  color: var(--text-muted);
}

.ideas-split {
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
  padding: 44px 20px;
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
  font-size: 0.96rem;
  color: var(--text-secondary);
}

.empty-reset-btn {
  margin-top: 8px;
  padding: 7px 14px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-primary);
  font-size: 0.92rem;
  font-weight: 500;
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
  .ideas-page {
    padding: 24px;
    gap: 14px;
  }

  .ideas-split {
    grid-template-columns: minmax(340px, 430px) 1fr;
  }

  .detail-desktop {
    display: block;
    position: sticky;
    top: 76px;
  }
}
</style>
