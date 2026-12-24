<script setup lang="ts">
import { computed, onMounted, onUnmounted, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  CheckSquare,
  Hash,
  Keyboard,
  Lightbulb,
  Lock,
  Mic,
  Sparkles,
  Users,
  X
} from 'lucide-vue-next'
import QuickTagPicker from '@/components/capture/QuickTagPicker.vue'
import RecordButton from '@/components/capture/RecordButton.vue'
import QuickTextBox from '@/components/capture/QuickTextBox.vue'
import { QUICK_TAGS } from '@/data/mockNotes'
import { useSpeechToText } from '@/composables/useSpeechToText'
import { useNotesStore } from '@/stores/notesStore'
import { useSpacesStore } from '@/stores/spacesStore'
import { formatRecordedAt, statusLabel } from '@/utils/formatters'

const route = useRoute()
const router = useRouter()
const store = useNotesStore()
const spacesStore = useSpacesStore()
const speech = useSpeechToText({ lang: 'ru-RU', interimResults: true })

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
const tagPickerOpen = shallowRef(false)
const selectedSpaceId = shallowRef<string | null>(null)
const selectedKind = shallowRef<'auto' | 'task' | 'idea'>('auto')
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

function handleSelectTag(tag: string | null) {
  selectedTag.value = tag
  if (tag) {
    tagPickerOpen.value = false
  }
}

const recentNotes = computed(() => store.sortedNotes.slice(0, 3))

const processingStatusLabel = computed(() => {
  if (isSubmitting.value) return 'Сохраняем запись…'
  const active = store.sortedNotes.find((n) =>
    ['uploading', 'queued', 'transcribed'].includes(n.status)
  )
  if (active) {
    if (active.status === 'uploading') return 'Отправляем аудио…'
    if (active.status === 'transcribed') return 'AI структурирует…'
    return 'Обработка…'
  }
  return null
})

function showSavedFeedback(message: string) {
  savedBanner.value = message
  setTimeout(() => {
    if (savedBanner.value === message) savedBanner.value = null
  }, 2600)
}

async function handleToggleRecord() {
  if (isSubmitting.value) return
  if (!speech.isListening.value) {
    await speech.start({ lang: 'ru-RU', interimResults: true })
    return
  }
  const transcript = await speech.stop()
  if (!transcript || transcript.length < 2) {
    if (!speech.errorMessage.value) {
      showSavedFeedback('Не удалось распознать речь. Попробуйте ещё раз.')
    }
    return
  }
  isSubmitting.value = true
  try {
    const kindHint = selectedKind.value === 'auto' ? null : selectedKind.value
    const created = await store.addTextNote(transcript, selectedTag.value, selectedSpaceId.value, kindHint)
    speech.reset()
    showSavedFeedback(
      store.isOffline
        ? `Сохранено офлайн (${statusLabel(created.status)})`
        : 'Заметка сохранена и отправляется…'
    )
  } finally {
    isSubmitting.value = false
  }
}

async function handleQuickText(text: string) {
  isSubmitting.value = true
  try {
    const kindHint = selectedKind.value === 'auto' ? null : selectedKind.value
    const created = await store.addTextNote(text, selectedTag.value, selectedSpaceId.value, kindHint)
    showSavedFeedback(
      store.isOffline
        ? `Текст сохранён офлайн (${statusLabel(created.status)})`
        : 'Заметка сохранена и отправляется…'
    )
  } finally {
    isSubmitting.value = false
  }
}

function handleBeforeUnload(e: BeforeUnloadEvent) {
  if (speech.isListening.value) {
    e.preventDefault()
    e.returnValue = ''
  }
}

watch(
  () => speech.isListening.value,
  (active) => {
    if (typeof window === 'undefined') return
    if (active) {
      window.addEventListener('beforeunload', handleBeforeUnload)
    } else {
      window.removeEventListener('beforeunload', handleBeforeUnload)
    }
  }
)

function applyRouteQuery() {
  const kind = route.query.kind
  const mode = route.query.mode
  const record = route.query.record
  if (!kind && !mode && !record) return

  if (kind === 'task' || kind === 'idea') {
    selectedKind.value = kind
  }
  if (mode === 'text') {
    inputMode.value = 'text'
  } else if (record === '1') {
    inputMode.value = 'voice'
    if (!speech.isListening.value) {
      void speech.start({ lang: 'ru-RU', interimResults: true })
    }
  }
  void router.replace({ path: '/' })
}

watch(
  () => route.fullPath,
  () => {
    applyRouteQuery()
  }
)

onMounted(() => {
  applyRouteQuery()
})

onUnmounted(() => {
  if (typeof window !== 'undefined') {
    window.removeEventListener('beforeunload', handleBeforeUnload)
  }
})
</script>

<template>
  <main class="capture-page">
    <section class="capture-top">
      <!-- 1. Пространство: скелетон при загрузке, чтобы блок не прыгал -->
      <div
        v-if="spacesStore.isSupported && !spacesStore.initialized"
        class="destination-bar"
        aria-hidden="true"
      >
        <div class="destination-chips">
          <span class="skeleton skeleton-pill" style="width: 84px" />
          <span class="skeleton skeleton-pill" style="width: 116px" />
        </div>
      </div>

      <div
        v-else-if="spacesStore.spaces.length > 0"
        class="destination-bar"
        role="group"
        aria-label="Пространство"
      >
        <div class="destination-chips">
          <button
            type="button"
            class="space-chip"
            :class="{ 'space-chip--active': selectedSpaceId === null }"
            :disabled="speech.isListening.value || isSubmitting"
            @click="selectedSpaceId = null"
          >
            <Lock :size="13" />
            <span>Личное</span>
          </button>
          <button
            v-for="space in spacesStore.spaces"
            :key="space.id"
            type="button"
            class="space-chip"
            :class="{ 'space-chip--active': selectedSpaceId === space.id }"
            :disabled="speech.isListening.value || isSubmitting"
            @click="selectedSpaceId = space.id"
          >
            <Users :size="13" />
            <span>{{ space.name }}</span>
          </button>
        </div>
      </div>

      <!-- 2. Тип записи: Авто / Дело / Идея -->
      <div
        v-if="!speech.isListening.value"
        class="kind-switch"
        role="group"
        aria-label="Тип записи"
      >
        <button
          type="button"
          class="kind-pill"
          :class="{ 'kind-pill--active': selectedKind === 'auto' }"
          :disabled="isSubmitting"
          @click="selectedKind = 'auto'"
        >
          <Sparkles :size="12" />
          <span>Авто</span>
        </button>
        <button
          type="button"
          class="kind-pill"
          :class="{ 'kind-pill--active': selectedKind === 'task' }"
          :disabled="isSubmitting"
          @click="selectedKind = 'task'"
        >
          <CheckSquare :size="12" />
          <span>Дело</span>
        </button>
        <button
          type="button"
          class="kind-pill"
          :class="{ 'kind-pill--active': selectedKind === 'idea' }"
          :disabled="isSubmitting"
          @click="selectedKind = 'idea'"
        >
          <Lightbulb :size="12" />
          <span>Идея</span>
        </button>
      </div>

      <!-- 3. Режим ввода + компактный контекстный тег (не смешиваем с пространствами) -->
      <div class="controls-row">
        <div
          v-if="!speech.isListening.value"
          class="mode-switch"
          role="tablist"
          aria-label="Режим ввода"
        >
          <button
            type="button"
            role="tab"
            class="mode-tab mode-tab--icon"
            :class="{ 'mode-tab--active': inputMode === 'voice' }"
            :aria-selected="inputMode === 'voice'"
            aria-label="Голос"
            title="Голос"
            @click="inputMode = 'voice'"
          >
            <Mic :size="18" />
          </button>
          <button
            type="button"
            role="tab"
            class="mode-tab mode-tab--icon"
            :class="{ 'mode-tab--active': inputMode === 'text' }"
            :aria-selected="inputMode === 'text'"
            aria-label="Текст"
            title="Текст"
            @click="inputMode = 'text'"
          >
            <Keyboard :size="18" />
          </button>
        </div>

        <div class="tag-trigger-wrap">
          <button
            v-if="selectedTag"
            type="button"
            class="tag-selected-pill"
            :disabled="speech.isListening.value || isSubmitting"
            title="Сбросить тег"
            @click="selectedTag = null"
          >
            <Hash :size="12" />
            <span>{{ selectedTag }}</span>
            <X :size="12" />
          </button>
          <button
            type="button"
            class="tag-toggle-btn"
            :class="{ 'tag-toggle-btn--open': tagPickerOpen }"
            :disabled="speech.isListening.value || isSubmitting"
            :aria-expanded="tagPickerOpen"
            :aria-label="selectedTag ? 'Сменить тег' : 'Добавить тег'"
            :title="selectedTag ? 'Сменить тег' : 'Добавить тег'"
            @click="tagPickerOpen = !tagPickerOpen"
          >
            <Hash :size="17" />
          </button>
        </div>
      </div>

      <QuickTagPicker
        v-if="tagPickerOpen && !speech.isListening.value"
        :tags="availableTags"
        :selected-tag="selectedTag"
        :disabled="speech.isListening.value || isSubmitting"
        @select="handleSelectTag"
        @add-tag="handleAddCustomTag"
      />

      <div v-if="speech.errorMessage.value" class="error-toast" role="alert">
        <AlertCircle :size="16" />
        <span>{{ speech.errorMessage.value }}</span>
      </div>

      <div v-else-if="savedBanner" class="saved-toast" role="status">
        <CheckCircle2 :size="16" />
        <span>{{ savedBanner }}</span>
      </div>
    </section>

    <section class="capture-center">
      <RecordButton
        v-if="inputMode === 'voice' || speech.isListening.value"
        :is-recording="speech.isListening.value"
        :is-paused="false"
        :is-processing="isSubmitting"
        :processing-label="processingStatusLabel"
        :elapsed-sec="speech.elapsedSec.value"
        :bars="[]"
        @toggle="handleToggleRecord"
        @toggle-pause="handleToggleRecord"
        @cancel="speech.cancel()"
      />

      <div
        v-if="speech.isListening.value || speech.transcript.value"
        class="capture-live-transcript"
        aria-live="polite"
      >
        <span v-if="speech.finalText.value">{{ speech.finalText.value }} </span>
        <span v-if="speech.interimText.value" class="capture-live-interim">{{ speech.interimText.value }}</span>
        <span v-if="!speech.transcript.value" class="capture-live-placeholder">Говорите — текст появится здесь…</span>
      </div>

      <QuickTextBox v-else-if="inputMode === 'text'" :disabled="isSubmitting" @submit="handleQuickText" />
    </section>

    <section v-if="recentNotes.length > 0 && !speech.isListening.value" class="recent-strip">
      <div class="recent-header">
        <span class="recent-title">Недавние</span>
        <div class="recent-links">
          <button type="button" class="recent-all-btn" @click="router.push('/tasks')">
            <span>Дела</span>
            <ArrowRight :size="13" />
          </button>
          <button type="button" class="recent-all-btn" @click="router.push('/ideas')">
            <span>Идеи</span>
            <ArrowRight :size="13" />
          </button>
        </div>
      </div>

      <div class="recent-list">
        <button
          v-for="note in recentNotes"
          :key="note.id"
          type="button"
          class="recent-card"
          @click="router.push({ name: 'note-detail', params: { id: note.id } })"
        >
          <div class="recent-card-main">
            <span class="recent-card-title">{{ note.title }}</span>
            <div class="recent-card-meta">
              <span>{{ formatRecordedAt(note.recorded_at) }}</span>
              <span v-if="note.space_name" class="recent-space">· {{ note.space_name }}</span>
              <span v-if="note.action_items.length > 0" class="recent-tasks">
                · <CheckSquare :size="11" />
                {{ note.action_items.filter((a) => a.done).length }}/{{ note.action_items.length }}
              </span>
            </div>
          </div>
          <span
            class="recent-card-status"
            :class="`recent-status--${note.status}`"
          >
            {{ statusLabel(note.status) }}
          </span>
        </button>
      </div>
    </section>
  </main>
</template>

<style scoped>
.capture-page {
  min-height: calc(100dvh - 128px);
  max-width: 720px;
  width: 100%;
  margin: 0 auto;
  padding: 14px 16px 20px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 14px;
  overflow-x: hidden;
}

.capture-top {
  width: 100%;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.destination-bar {
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 2px 0;
}

.destination-chips {
  display: flex;
  align-items: center;
  gap: 8px;
  overflow-x: auto;
  scrollbar-width: none;
  padding: 2px 4px;
}

.destination-chips::-webkit-scrollbar {
  display: none;
}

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
  transition: border-color 0.15s ease, background-color 0.15s ease, color 0.15s ease;
}

.space-chip--active {
  border-color: var(--accent-primary);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-weight: 600;
}

.space-chip:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.controls-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.mode-switch {
  display: inline-grid;
  grid-template-columns: repeat(2, 1fr);
  padding: 3px;
  border-radius: var(--radius-full);
  background: var(--bg-surface-muted);
  border: 1px solid var(--border-subtle);
}

.mode-tab {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  padding: 5px 14px;
  border: none;
  border-radius: var(--radius-full);
  background: transparent;
  color: var(--text-secondary);
  font-size: 0.9rem;
  font-weight: 500;
  transition: background-color 0.15s ease, color 0.15s ease, box-shadow 0.15s ease;
}

.mode-tab--icon {
  width: 44px;
  height: 36px;
  padding: 0;
}

.mode-tab--active {
  background: var(--bg-surface);
  color: var(--text-primary);
  box-shadow: var(--shadow-sm);
  font-weight: 600;
}

.tag-trigger-wrap {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-left: auto;
}

.tag-selected-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 5px 10px;
  border-radius: var(--radius-full);
  border: 1px solid var(--accent-primary);
  background: var(--accent-primary);
  color: var(--text-on-accent);
  font-size: 0.84rem;
  font-weight: 600;
}

.tag-toggle-btn {
  width: 40px;
  height: 40px;
  display: grid;
  place-items: center;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  transition: border-color 0.15s ease, color 0.15s ease;
}

.tag-toggle-btn--open {
  border-style: solid;
  border-color: var(--accent-primary);
  color: var(--accent-primary-text);
}

.tag-toggle-btn:disabled,
.tag-selected-pill:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.saved-toast,
.error-toast {
  align-self: center;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 6px 14px;
  border-radius: var(--radius-full);
  font-size: 0.9rem;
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

.capture-live-transcript {
  width: 100%;
  max-width: 560px;
  min-height: 54px;
  padding: 12px 16px;
  border-radius: 16px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-primary);
  font-size: 0.98rem;
  line-height: 1.48;
  word-break: break-word;
}

.capture-live-interim {
  color: var(--text-secondary);
  font-style: italic;
}

.capture-live-placeholder {
  color: var(--text-muted);
}

.capture-center {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 14px;
  width: 100%;
  padding: 4px 0;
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
  font-size: 0.84rem;
  font-weight: 700;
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
  font-size: 0.9rem;
  font-weight: 500;
}

.recent-list {
  width: 100%;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.recent-card {
  width: 100%;
  min-width: 0;
  padding: 13px 16px;
  border-radius: 18px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  text-align: left;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.recent-card:hover {
  border-color: var(--border-strong);
}

.recent-card-main {
  min-width: 0;
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.recent-card-title {
  font-size: 0.98rem;
  font-weight: 600;
  color: var(--text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.recent-card-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
  font-size: 0.8rem;
  color: var(--text-muted);
}

.recent-space {
  color: var(--accent-primary-text);
  font-weight: 500;
}

.recent-tasks {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  color: var(--text-secondary);
}

.recent-card-status {
  flex-shrink: 0;
  padding: 2px 8px;
  border-radius: var(--radius-full);
  font-size: 0.72rem;
  font-weight: 600;
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
}

.recent-status--structured {
  color: var(--status-success);
  background: var(--status-success-soft);
}

.recent-status--failed {
  color: var(--status-danger);
  background: var(--status-danger-soft);
}

.recent-status--queued,
.recent-status--transcribed,
.recent-status--uploading {
  color: var(--status-warning);
  background: var(--status-warning-soft);
}

.kind-switch {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px;
  border-radius: var(--radius-full);
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  align-self: center;
}

.kind-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 14px;
  border-radius: var(--radius-full);
  border: none;
  background: transparent;
  color: var(--text-secondary);
  font-size: 0.88rem;
  font-weight: 500;
  white-space: nowrap;
}

.kind-pill--active {
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-weight: 600;
}

.recent-links {
  display: inline-flex;
  align-items: center;
  gap: 10px;
}
</style>
