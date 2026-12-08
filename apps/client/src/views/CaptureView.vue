<script setup lang="ts">
import { computed, shallowRef } from 'vue'
import { useRouter } from 'vue-router'
import { AlertCircle, ArrowRight, CheckCircle2, Keyboard, Mic, Users } from 'lucide-vue-next'
import QuickTagPicker from '@/components/capture/QuickTagPicker.vue'
import RecordButton from '@/components/capture/RecordButton.vue'
import QuickTextBox from '@/components/capture/QuickTextBox.vue'
import { QUICK_TAGS } from '@/data/mockNotes'
import { useRecorder } from '@/composables/useRecorder'
import { useNotesStore } from '@/stores/notesStore'
import { useSpacesStore } from '@/stores/spacesStore'
import { statusLabel } from '@/utils/formatters'

const router = useRouter()
const store = useNotesStore()
const spacesStore = useSpacesStore()
const recorder = useRecorder()

const CUSTOM_TAGS_KEY = 'popolochkam_custom_tags'

function loadCustomTags(): string[] {
  try {
    const raw = localStorage.getItem(CUSTOM_TAGS_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    return Array.isArray(parsed) ? parsed.filter((t): t is string => typeof t === 'string') : []
  } catch {
    return []
  }
}

const customTags = shallowRef<string[]>(loadCustomTags())
const selectedTag = shallowRef<string | null>(null)
const selectedSpaceId = shallowRef<string | null>(null)
const savedBanner = shallowRef<string | null>(null)
const isSubmitting = shallowRef(false)
const inputMode = shallowRef<'voice' | 'text'>('voice')

const availableTags = computed(() => {
  const set = new Set<string>([...QUICK_TAGS, ...customTags.value, ...store.allTags])
  return [...set]
})

function handleAddCustomTag(tag: string) {
  if (!customTags.value.includes(tag) && !QUICK_TAGS.includes(tag)) {
    customTags.value = [...customTags.value, tag]
    try {
      localStorage.setItem(CUSTOM_TAGS_KEY, JSON.stringify(customTags.value))
    } catch {
      // ignore storage quota errors
    }
  }
}

const recentNotes = computed(() => store.sortedNotes.slice(0, 2))

function showSavedFeedback(message: string) {
  savedBanner.value = message
  setTimeout(() => {
    if (savedBanner.value === message) savedBanner.value = null
  }, 2600)
}

async function handleToggleRecord() {
  if (!recorder.isRecording.value) {
    await recorder.start()
    return
  }
  const audio = await recorder.stop()
  if (!audio) return
  isSubmitting.value = true
  try {
    const created = await store.addVoiceNote(audio, selectedTag.value, selectedSpaceId.value)
    showSavedFeedback(
      store.isOffline
        ? `Сохранено офлайн (${statusLabel(created.status)})`
        : 'Запись сохранена и отправляется…'
    )
  } finally {
    isSubmitting.value = false
  }
}

async function handleQuickText(text: string) {
  isSubmitting.value = true
  try {
    const created = await store.addTextNote(text, selectedTag.value, selectedSpaceId.value)
    showSavedFeedback(
      store.isOffline
        ? `Текст сохранён офлайн (${statusLabel(created.status)})`
        : 'Заметка сохранена и отправляется…'
    )
  } finally {
    isSubmitting.value = false
  }
}
</script>

<template>
  <main class="capture-page">
    <section class="capture-top">
      <div class="capture-heading">
        <h1 class="page-title">Быстрый захват</h1>
        <p class="page-subtitle">Тег по желанию</p>
      </div>

      <QuickTagPicker
        :tags="availableTags"
        :selected-tag="selectedTag"
        :disabled="recorder.isRecording.value || isSubmitting"
        @select="selectedTag = $event"
        @add-tag="handleAddCustomTag"
      />

      <div
        v-if="spacesStore.spaces.length > 0"
        class="space-picker"
        role="group"
        aria-label="Пространство для заметки"
      >
        <button
          type="button"
          class="space-chip"
          :class="{ 'space-chip--active': selectedSpaceId === null }"
          @click="selectedSpaceId = null"
        >
          Личное
        </button>
        <button
          v-for="space in spacesStore.spaces"
          :key="space.id"
          type="button"
          class="space-chip"
          :class="{ 'space-chip--active': selectedSpaceId === space.id }"
          @click="selectedSpaceId = space.id"
        >
          <Users :size="12" />
          <span>{{ space.name }}</span>
        </button>
      </div>

      <div v-if="recorder.errorMessage.value" class="error-toast" role="alert">
        <AlertCircle :size="16" />
        <span>{{ recorder.errorMessage.value }}</span>
      </div>

      <div v-else-if="savedBanner" class="saved-toast" role="status">
        <CheckCircle2 :size="16" />
        <span>{{ savedBanner }}</span>
      </div>
    </section>

    <section class="capture-center">
      <div
        v-if="!recorder.isRecording.value"
        class="mode-switch"
        role="tablist"
        aria-label="Режим ввода"
      >
        <button
          type="button"
          role="tab"
          class="mode-tab"
          :class="{ 'mode-tab--active': inputMode === 'voice' }"
          :aria-selected="inputMode === 'voice'"
          @click="inputMode = 'voice'"
        >
          <Mic :size="15" />
          <span>Голос</span>
        </button>
        <button
          type="button"
          role="tab"
          class="mode-tab"
          :class="{ 'mode-tab--active': inputMode === 'text' }"
          :aria-selected="inputMode === 'text'"
          @click="inputMode = 'text'"
        >
          <Keyboard :size="15" />
          <span>Текст</span>
        </button>
      </div>

      <RecordButton
        v-if="inputMode === 'voice' || recorder.isRecording.value"
        :is-recording="recorder.isRecording.value"
        :elapsed-sec="recorder.elapsedSec.value"
        :bars="recorder.bars.value"
        @toggle="handleToggleRecord"
        @cancel="recorder.cancel()"
      />

      <QuickTextBox v-else :disabled="isSubmitting" @submit="handleQuickText" />
    </section>

    <section v-if="recentNotes.length > 0 && !recorder.isRecording.value" class="recent-strip">
      <div class="recent-header">
        <span class="recent-title">Последние записи</span>
        <button type="button" class="recent-all-btn" @click="router.push('/inbox')">
          <span>Все полочки</span>
          <ArrowRight :size="14" />
        </button>
      </div>

      <div class="recent-grid">
        <button
          v-for="note in recentNotes"
          :key="note.id"
          type="button"
          class="recent-card"
          @click="router.push({ path: '/inbox', query: { note: note.id } })"
        >
          <span class="recent-card-title">{{ note.title }}</span>
          <span class="recent-card-status">{{ statusLabel(note.status) }}</span>
        </button>
      </div>
    </section>
  </main>
</template>

<style scoped>
.capture-page {
  min-height: calc(100dvh - 140px);
  max-width: 720px;
  width: 100%;
  margin: 0 auto;
  padding: 20px 16px 24px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 24px;
  overflow-x: hidden;
}

.capture-top {
  width: 100%;
  min-width: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
}

.capture-heading {
  text-align: center;
}

.page-title {
  margin: 0;
  font-size: 1.5rem;
  font-weight: 700;
  letter-spacing: -0.02em;
}

.page-subtitle {
  margin: 4px 0 0;
  font-size: 0.9rem;
  color: var(--text-secondary);
}

.space-picker {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 6px;
  overflow-x: auto;
  padding: 2px 4px;
  scrollbar-width: none;
}

.space-picker::-webkit-scrollbar {
  display: none;
}

.space-chip {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 10px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 0.78rem;
  font-weight: 500;
}

.space-chip--active {
  border-color: var(--accent-primary);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-weight: 600;
}

.saved-toast,
.error-toast {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 7px 14px;
  border-radius: var(--radius-full);
  font-size: 0.85rem;
  font-weight: 500;
}

.saved-toast {
  background: var(--status-success-soft);
  color: var(--status-success);
}

.error-toast {
  background: var(--status-danger-soft);
  color: var(--status-danger);
}

.capture-center {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 22px;
  margin: auto 0;
  width: 100%;
}

.mode-switch {
  display: inline-grid;
  grid-template-columns: repeat(2, 1fr);
  padding: 4px;
  border-radius: var(--radius-full);
  background: var(--bg-surface-muted);
  border: 1px solid var(--border-subtle);
}

.mode-tab {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 6px 16px;
  border: none;
  border-radius: var(--radius-full);
  background: transparent;
  color: var(--text-secondary);
  font-size: 0.85rem;
  font-weight: 500;
  transition: background-color 0.15s ease, color 0.15s ease, box-shadow 0.15s ease;
}

.mode-tab--active {
  background: var(--bg-surface);
  color: var(--text-primary);
  box-shadow: var(--shadow-sm);
  font-weight: 600;
}

.recent-strip {
  width: 100%;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.recent-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.recent-title {
  font-size: 0.8rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--text-muted);
}

.recent-all-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  border: none;
  background: transparent;
  color: var(--accent-primary-text);
  font-size: 0.85rem;
  font-weight: 500;
}

.recent-grid {
  width: 100%;
  min-width: 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 8px;
}

.recent-card {
  width: 100%;
  min-width: 0;
  padding: 10px 14px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  text-align: left;
  overflow: hidden;
}

.recent-card:hover {
  border-color: var(--border-strong);
}

.recent-card-title {
  min-width: 0;
  flex: 1;
  font-size: 0.9rem;
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.recent-card-status {
  flex-shrink: 0;
  font-size: 0.75rem;
  color: var(--text-muted);
}

@media (min-width: 640px) {
  .recent-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
