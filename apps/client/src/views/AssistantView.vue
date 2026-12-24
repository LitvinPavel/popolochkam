<script setup lang="ts">
import { nextTick, ref, shallowRef } from 'vue'
import { useRouter } from 'vue-router'
import {
  AlertCircle,
  ArrowUp,
  ArrowUpRight,
  CalendarRange,
  Loader2,
  Mic,
  RotateCcw,
  Sparkles,
  Users,
  X
} from 'lucide-vue-next'
import { useSpeechToText } from '@/composables/useSpeechToText'
import { useToast } from '@/composables/useToast'
import type {
  NotesAskResponse,
  WeeklyDigestResponse
} from '@/services/sync/ApiSyncTransport'
import { useNotesStore } from '@/stores/notesStore'
import { useSpacesStore } from '@/stores/spacesStore'
import { humanizeError } from '@/utils/errorMessages'
import { formatRecordedAt } from '@/utils/formatters'

type AssistantTab = 'ask' | 'digest'

interface AssistantChatMessage {
  id: string
  role: 'user' | 'assistant'
  text: string
  sources?: NotesAskResponse['sources']
  isError?: boolean
}

const router = useRouter()
const store = useNotesStore()
const spacesStore = useSpacesStore()
const toast = useToast()

const activeTab = shallowRef<AssistantTab>('ask')
const spaceFilter = shallowRef<'all' | 'personal' | string>('all')

const askQuestion = shallowRef('')
const speech = useSpeechToText({ lang: 'ru-RU', interimResults: true })
const askLoading = shallowRef(false)
const chatMessages = ref<AssistantChatMessage[]>([])
const scrollContainer = ref<HTMLElement | null>(null)

const digestDays = shallowRef<7 | 14 | 30>(7)
const digestLoading = shallowRef(false)
const digestError = shallowRef<string | null>(null)
const digestData = ref<WeeklyDigestResponse | null>(null)

const QUICK_ASK_PROMPTS = [
  'Какие у меня открытые задачи?',
  'Что нового по проектам?',
  'Какие идеи я недавно записывал?'
]

async function scrollToBottom() {
  await nextTick()
  if (scrollContainer.value) {
    scrollContainer.value.scrollTop = scrollContainer.value.scrollHeight
  }
}

function switchTab(tab: AssistantTab) {
  activeTab.value = tab
  if (tab === 'digest' && !digestData.value && !digestLoading.value) {
    void loadDigest(digestDays.value)
  }
}

function selectSpace(space: string) {
  spaceFilter.value = space
  if (activeTab.value === 'digest') {
    void loadDigest(digestDays.value)
  }
}

function openNote(noteId: string) {
  void router.push({ name: 'note-detail', params: { id: noteId } })
}

function openTag(tag: string) {
  void router.push({ path: '/inbox', query: { tag } })
}

async function submitAsk(preset?: string) {
  const q = (preset ?? askQuestion.value).trim()
  if (q.length < 2 || askLoading.value) return

  askQuestion.value = ''
  chatMessages.value.push({
    id: `u-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    role: 'user',
    text: q
  })
  await scrollToBottom()

  askLoading.value = true
  try {
    const res = await store.askKnowledgeBase(q, spaceFilter.value)
    chatMessages.value.push({
      id: `a-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      role: 'assistant',
      text: res.answer,
      sources: res.sources
    })
  } catch (err) {
    chatMessages.value.push({
      id: `e-${Date.now()}`,
      role: 'assistant',
      text: humanizeError(err, 'Не удалось получить ответ. Попробуйте ещё раз.'),
      isError: true
    })
  } finally {
    askLoading.value = false
    await scrollToBottom()
  }
}

function formatElapsed(sec: number): string {
  const m = Math.floor(sec / 60)
  const s = sec % 60
  return `${m}:${String(s).padStart(2, '0')}`
}

async function startVoiceQuestion() {
  if (askLoading.value || speech.isListening.value) return
  const started = await speech.start({ lang: 'ru-RU', interimResults: true })
  if (!started && speech.errorMessage.value) {
    toast.error(speech.errorMessage.value)
  }
}

async function cancelVoiceQuestion() {
  await speech.cancel()
}

async function stopAndSendVoiceQuestion() {
  if (!speech.isListening.value) return
  const transcript = await speech.stop()
  if (!transcript || transcript.length < 2) {
    if (speech.errorMessage.value) {
      toast.error(speech.errorMessage.value)
    } else {
      toast.info('Не удалось распознать речь. Попробуйте ещё раз.')
    }
    return
  }
  await submitAsk(transcript)
}

async function loadDigest(days = digestDays.value) {
  digestDays.value = days as 7 | 14 | 30
  digestLoading.value = true
  digestError.value = null
  try {
    digestData.value = await store.fetchWeeklyDigest(days, spaceFilter.value)
  } catch (err) {
    digestError.value = humanizeError(err, 'Не удалось загрузить обзор недели.')
  } finally {
    digestLoading.value = false
  }
}
</script>

<template>
  <main class="assistant-page">
    <header class="assistant-topbar">
      <div class="assistant-topbar-main">
        <div class="assistant-title-row">
          <Sparkles :size="19" class="accent-icon" />
          <h1 class="page-title">Ассистент</h1>
        </div>

        <div class="mode-tabs" role="tablist" aria-label="Режим ассистента">
          <button
            type="button"
            role="tab"
            class="mode-tab"
            :class="{ 'mode-tab--active': activeTab === 'ask' }"
            :aria-selected="activeTab === 'ask'"
            @click="switchTab('ask')"
          >
            <Sparkles :size="15" />
            <span>Вопросы</span>
          </button>
          <button
            type="button"
            role="tab"
            class="mode-tab"
            :class="{ 'mode-tab--active': activeTab === 'digest' }"
            :aria-selected="activeTab === 'digest'"
            @click="switchTab('digest')"
          >
            <CalendarRange :size="15" />
            <span>Обзор</span>
          </button>
        </div>
      </div>

      <div v-if="spacesStore.spaces.length > 0" class="space-tabs-wrap">
        <div class="space-tabs" role="tablist" aria-label="Область поиска">
          <button
            type="button"
            class="space-tab"
            :class="{ 'space-tab--active': spaceFilter === 'all' }"
            @click="selectSpace('all')"
          >
            Все
          </button>
          <button
            type="button"
            class="space-tab"
            :class="{ 'space-tab--active': spaceFilter === 'personal' }"
            @click="selectSpace('personal')"
          >
            Личное
          </button>
          <button
            v-for="space in spacesStore.spaces"
            :key="space.id"
            type="button"
            class="space-tab"
            :class="{ 'space-tab--active': spaceFilter === space.id }"
            @click="selectSpace(space.id)"
          >
            <Users :size="13" />
            <span>{{ space.name }}</span>
          </button>
        </div>
      </div>
    </header>

    <section v-if="activeTab === 'ask'" class="assistant-workspace" aria-label="Спросить ассистента">
      <div ref="scrollContainer" class="chat-messages">
        <div v-if="chatMessages.length === 0" class="chat-empty">
          <div class="chat-empty-badge">
            <Sparkles :size="22" />
          </div>
          <h2 class="chat-empty-title">Спросить ассистента</h2>
          <p class="chat-empty-subtitle">
            Понимает смысл вопроса, ищет по делам, идеям и заметкам и отвечает со ссылками на источники.
          </p>

          <div class="chat-suggestions" aria-label="Примеры вопросов">
            <button
              v-for="prompt in QUICK_ASK_PROMPTS"
              :key="prompt"
              type="button"
              class="suggestion-card"
              :disabled="askLoading"
              @click="submitAsk(prompt)"
            >
              {{ prompt }}
            </button>
          </div>
        </div>

        <div v-else class="chat-thread">
          <div
            v-for="msg in chatMessages"
            :key="msg.id"
            class="chat-msg"
            :class="[`chat-msg--${msg.role}`, { 'chat-msg--error': msg.isError }]"
          >
            <div class="msg-bubble">
              <div v-if="msg.isError" class="msg-error-head">
                <AlertCircle :size="16" />
                <span>Ошибка</span>
              </div>
              <p class="msg-text">{{ msg.text }}</p>

              <div v-if="msg.sources && msg.sources.length > 0" class="ask-sources">
                <span class="section-label">Источники</span>
                <div class="sources-grid">
                  <button
                    v-for="(src, idx) in msg.sources"
                    :key="src.id"
                    type="button"
                    class="source-card"
                    @click="openNote(src.id)"
                  >
                    <div class="source-top">
                      <span class="source-num">[{{ idx + 1 }}]</span>
                      <span class="source-title">{{ src.title }}</span>
                      <ArrowUpRight :size="14" class="source-arrow" />
                    </div>
                    <span class="source-date">{{ formatRecordedAt(src.recorded_at) }}</span>
                    <span v-if="src.snippet" class="source-snippet">{{ src.snippet }}</span>
                  </button>
                </div>
              </div>
            </div>
          </div>

          <div v-if="askLoading" class="chat-msg chat-msg--assistant">
            <div class="msg-avatar" aria-hidden="true">
              <Loader2 :size="15" class="spin-icon" />
            </div>
            <div class="msg-bubble msg-bubble--thinking">
              <span>Ищу по заметкам…</span>
            </div>
          </div>
        </div>
      </div>

      <div class="chat-composer-wrap">
        <form v-if="!speech.isListening.value" class="chat-composer" @submit.prevent="submitAsk()">
          <input
            v-model="askQuestion"
            type="text"
            class="chat-input"
            placeholder="Спросить по заметкам"
            :disabled="askLoading"
          />
          <button
            type="button"
            class="chat-mic-btn"
            :disabled="askLoading"
            aria-label="Задать вопрос голосом"
            title="Задать вопрос голосом"
            @click="startVoiceQuestion"
          >
            <Mic :size="18" />
          </button>
          <button
            type="submit"
            class="chat-send-btn"
            :disabled="askLoading || askQuestion.trim().length < 2"
            aria-label="Спросить"
          >
            <Loader2 v-if="askLoading" :size="17" class="spin-icon" />
            <ArrowUp v-else :size="18" />
          </button>
        </form>

        <div v-else class="chat-composer chat-composer--recording">
          <div class="recording-status">
            <span class="recording-dot" aria-hidden="true" />
            <div class="live-transcript-box">
              <span v-if="speech.finalText.value">{{ speech.finalText.value }} </span>
              <span v-if="speech.interimText.value" class="live-interim">{{ speech.interimText.value }}</span>
              <span v-if="!speech.transcript.value" class="recording-label">
                Слушаю вопрос… {{ formatElapsed(speech.elapsedSec.value) }}
              </span>
            </div>
          </div>
          <button
            type="button"
            class="chat-cancel-btn"
            aria-label="Отменить запись"
            title="Отменить запись"
            @click="cancelVoiceQuestion"
          >
            <X :size="17" />
          </button>
          <button
            type="button"
            class="chat-send-btn"
            aria-label="Отправить голосовой вопрос"
            title="Отправить"
            @click="stopAndSendVoiceQuestion"
          >
            <ArrowUp :size="18" />
          </button>
        </div>
      </div>
    </section>

    <section v-else class="digest-scroll" aria-label="Обзор недели">
      <div class="digest-container">
        <section class="assistant-card">
          <header class="digest-head">
            <div>
              <h2 class="card-title">Обзор за {{ digestDays }} дн.</h2>
              <p class="card-subtitle">Сводка по заметкам, идеям и незавершённым задачам</p>
            </div>

            <div class="digest-controls">
              <div class="digest-period-tabs">
                <button
                  v-for="d in ([7, 14, 30] as const)"
                  :key="d"
                  type="button"
                  class="digest-period-btn"
                  :class="{ 'digest-period-btn--active': digestDays === d }"
                  :disabled="digestLoading"
                  @click="loadDigest(d)"
                >
                  {{ d }}д
                </button>
              </div>
              <button
                type="button"
                class="icon-refresh-btn"
                title="Обновить обзор"
                aria-label="Обновить обзор"
                :disabled="digestLoading"
                @click="loadDigest(digestDays)"
              >
                <RotateCcw :size="15" :class="{ 'spin-icon': digestLoading }" />
              </button>
            </div>
          </header>

          <div v-if="digestLoading && !digestData" class="digest-skeleton" aria-hidden="true">
            <div class="digest-stats-grid">
              <div v-for="idx in 4" :key="idx" class="digest-stat">
                <span class="skeleton skeleton-line skeleton-line--lg" style="width: 44px" />
                <span class="skeleton skeleton-line" style="width: 72px" />
              </div>
            </div>
            <div class="digest-skeleton-lines">
              <span class="skeleton skeleton-line" style="width: 96%" />
              <span class="skeleton skeleton-line" style="width: 88%" />
              <span class="skeleton skeleton-line" style="width: 64%" />
            </div>
            <div class="ask-suggestions">
              <span class="skeleton skeleton-pill" style="width: 88px" />
              <span class="skeleton skeleton-pill" style="width: 108px" />
              <span class="skeleton skeleton-pill" style="width: 76px" />
            </div>
            <div class="digest-tasks-list">
              <span class="skeleton skeleton-line" style="height: 36px" />
              <span class="skeleton skeleton-line" style="height: 36px" />
            </div>
          </div>

          <p v-else-if="digestError" class="ask-error">{{ digestError }}</p>

          <template v-else-if="digestData">
            <div class="digest-stats-grid">
              <div class="digest-stat">
                <span class="digest-stat-val">{{ digestData.total_notes }}</span>
                <span class="digest-stat-label">заметок</span>
              </div>
              <div class="digest-stat">
                <span class="digest-stat-val">{{ digestData.ideas_count }}</span>
                <span class="digest-stat-label">идей</span>
              </div>
              <div class="digest-stat">
                <span class="digest-stat-val">{{ digestData.open_tasks_count }}</span>
                <span class="digest-stat-label">открыто задач</span>
              </div>
              <div class="digest-stat">
                <span class="digest-stat-val">{{ digestData.completed_tasks_count }}</span>
                <span class="digest-stat-label">выполнено</span>
              </div>
            </div>

            <p class="ask-answer-text">{{ digestData.ai_summary }}</p>

            <div v-if="digestData.top_topics.length > 0" class="digest-subsection">
              <span class="section-label">Частые темы</span>
              <div class="ask-suggestions">
                <button
                  v-for="topic in digestData.top_topics"
                  :key="topic.tag"
                  type="button"
                  class="ask-chip"
                  @click="openTag(topic.tag)"
                >
                  #{{ topic.tag }} ({{ topic.count }})
                </button>
              </div>
            </div>

            <div v-if="digestData.open_tasks.length > 0" class="digest-subsection">
              <span class="section-label">Незавершённые задачи</span>
              <div class="digest-tasks-list">
                <button
                  v-for="(task, idx) in digestData.open_tasks.slice(0, 8)"
                  :key="`${task.note_id}-${idx}`"
                  type="button"
                  class="digest-task-btn"
                  @click="openNote(task.note_id)"
                >
                  <span class="digest-task-text">{{ task.text }}</span>
                  <span class="digest-task-note">{{ task.note_title }}</span>
                </button>
              </div>
            </div>

            <div v-if="digestData.highlight_notes.length > 0" class="digest-subsection">
              <span class="section-label">Заметки периода</span>
              <div class="sources-grid">
                <button
                  v-for="(item, idx) in digestData.highlight_notes"
                  :key="item.id"
                  type="button"
                  class="source-card"
                  @click="openNote(item.id)"
                >
                  <div class="source-top">
                    <span class="source-num">[{{ idx + 1 }}]</span>
                    <span class="source-title">{{ item.title }}</span>
                    <ArrowUpRight :size="14" class="source-arrow" />
                  </div>
                  <span class="source-date">{{ formatRecordedAt(item.recorded_at) }}</span>
                </button>
              </div>
            </div>
          </template>
        </section>
      </div>
    </section>
  </main>
</template>

<style scoped>
.assistant-page {
  width: 100%;
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: var(--bg-canvas);
}

.assistant-topbar {
  width: 100%;
  padding: 10px 14px 8px;
  border-bottom: 1px solid color-mix(in srgb, var(--border-subtle) 60%, transparent);
  background: var(--bg-canvas);
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex-shrink: 0;
}

@media (min-width: 820px) {
  .assistant-topbar {
    padding: 12px 24px 10px;
  }
}

.assistant-topbar-main {
  display: flex;
  flex-wrap: nowrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
}

.assistant-title-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
}

.accent-icon {
  color: var(--accent-primary);
  flex-shrink: 0;
}

.page-title {
  margin: 0;
  font-size: 1.2rem;
  font-weight: 700;
  white-space: nowrap;
}

@media (max-width: 480px) {
  .page-title {
    font-size: 1.05rem;
  }
}

.mode-tabs {
  display: inline-grid;
  grid-template-columns: repeat(2, auto);
  padding: 3px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface-muted);
  gap: 3px;
  flex-shrink: 0;
}

.mode-tab {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  padding: 6px 11px;
  border: none;
  border-radius: var(--radius-full);
  background: transparent;
  color: var(--text-secondary);
  font-size: 0.84rem;
  font-weight: 500;
  white-space: nowrap;
  flex-shrink: 0;
}

.mode-tab--active {
  background: var(--bg-surface);
  color: var(--text-primary);
  box-shadow: var(--shadow-sm);
  font-weight: 600;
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
}

.space-tabs::-webkit-scrollbar {
  display: none;
}

.space-tab {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 11px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  color: var(--text-secondary);
  font-size: 0.8rem;
  font-weight: 500;
  white-space: nowrap;
}

.space-tab--active {
  border-color: var(--accent-primary);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-weight: 600;
}

.assistant-workspace {
  position: relative;
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
  overflow: hidden;
  background: var(--bg-canvas);
}

.chat-messages {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 18px 18px 112px;
  display: flex;
  flex-direction: column;
}

.chat-empty {
  margin: auto;
  max-width: 580px;
  width: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 10px;
  padding: 12px 0;
}

.chat-empty-badge {
  width: 44px;
  height: 44px;
  border-radius: var(--radius-full);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  display: grid;
  place-items: center;
}

.chat-empty-title {
  margin: 0;
  font-size: 1.2rem;
  font-weight: 700;
}

.chat-empty-subtitle {
  margin: 0;
  font-size: 0.94rem;
  line-height: 1.5;
  color: var(--text-secondary);
  max-width: 460px;
}

.chat-suggestions {
  width: 100%;
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 8px;
  margin-top: 8px;
}

.suggestion-card {
  padding: 11px 13px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-primary);
  font-size: 0.88rem;
  line-height: 1.5;
  text-align: left;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.suggestion-card:hover:not(:disabled) {
  border-color: var(--accent-primary);
  background: var(--accent-primary-soft);
}

.chat-thread {
  width: 100%;
  max-width: 780px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 22px;
}

.chat-msg {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}

.chat-msg--user {
  justify-content: flex-end;
}

.chat-msg--assistant {
  justify-content: flex-start;
}

.msg-avatar {
  width: 28px;
  height: 28px;
  border-radius: var(--radius-full);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  display: grid;
  place-items: center;
  flex-shrink: 0;
  margin-top: 2px;
}

.chat-msg--error .msg-avatar {
  background: var(--status-danger-soft);
  color: var(--status-danger);
}

.msg-bubble {
  min-width: 0;
  font-size: 1rem;
  line-height: 1.62;
}

.msg-error-head {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 4px;
  font-weight: 600;
  font-size: 0.9rem;
}

.chat-msg--user .msg-bubble {
  max-width: min(560px, 86%);
  padding: 12px 18px;
  border-radius: 24px;
  border-bottom-right-radius: 6px;
  background: var(--bg-surface-muted);
  border: 1px solid var(--border-subtle);
  color: var(--text-primary);
  line-height: 1.5;
}

.chat-msg--assistant .msg-bubble {
  width: 100%;
  padding: 0;
  background: transparent;
  border: none;
  color: var(--text-primary);
}

.chat-msg--error .msg-bubble {
  background: var(--status-danger-soft);
  border-color: color-mix(in srgb, var(--status-danger) 35%, transparent);
  color: var(--status-danger);
}

.msg-bubble--thinking {
  color: var(--text-muted);
  font-style: italic;
}

.msg-text {
  margin: 0;
  white-space: pre-line;
}

.ask-sources {
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px solid var(--border-subtle);
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.chat-composer-wrap {
  position: fixed;
  left: 0;
  right: 0;
  bottom: calc(var(--nav-height) + var(--safe-bottom));
  z-index: 25;
  padding: 22px 14px 12px;
  background: linear-gradient(
    to bottom,
    transparent 0%,
    color-mix(in srgb, var(--bg-canvas) 88%, transparent) 42%,
    var(--bg-canvas) 100%
  );
  pointer-events: none;
}

@media (min-width: 820px) {
  .chat-composer-wrap {
    bottom: 0;
    padding: 22px 24px 16px;
  }
}

.chat-composer {
  pointer-events: auto;
  max-width: 780px;
  margin: 0 auto;
  min-height: 54px;
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 5px 8px 5px 18px;
  border-radius: 28px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.22);
}

.chat-composer:focus-within {
  border-color: var(--accent-primary);
}

.chat-input {
  flex: 1;
  min-width: 0;
  border: none;
  outline: none;
  background: transparent;
  color: var(--text-primary);
  font-size: 1rem;
  padding: 8px 0;
}

.chat-send-btn {
  width: 42px;
  height: 42px;
  border-radius: var(--radius-full);
  border: none;
  background: var(--accent-primary);
  color: var(--text-on-accent);
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

.chat-send-btn:disabled {
  background: var(--bg-surface-muted);
  color: var(--text-muted);
  cursor: not-allowed;
}

.chat-mic-btn,
.chat-cancel-btn {
  width: 42px;
  height: 42px;
  border-radius: var(--radius-full);
  border: none;
  background: transparent;
  color: var(--text-secondary);
  display: grid;
  place-items: center;
  flex-shrink: 0;
  transition: color 0.15s ease, border-color 0.15s ease, background-color 0.15s ease;
}

.chat-mic-btn:hover:not(:disabled) {
  border-color: var(--accent-primary);
  color: var(--accent-primary-text);
  background: var(--accent-primary-soft);
}

.chat-mic-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.chat-composer--recording {
  border-color: var(--status-danger);
}

.recording-status {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 8px;
}

.recording-dot {
  width: 9px;
  height: 9px;
  border-radius: var(--radius-full);
  background: var(--status-danger);
  flex-shrink: 0;
  animation: pulse-dot 1.2s ease-in-out infinite;
}

.recording-label {
  font-size: 0.96rem;
  font-weight: 500;
  color: var(--text-primary);
}

.live-transcript-box {
  flex: 1;
  min-width: 0;
  font-size: 0.96rem;
  line-height: 1.38;
  color: var(--text-primary);
  max-height: 76px;
  overflow-y: auto;
  word-break: break-word;
}

.live-interim {
  color: var(--text-secondary);
  font-style: italic;
}

@keyframes pulse-dot {
  0%,
  100% {
    opacity: 1;
    transform: scale(1);
  }
  50% {
    opacity: 0.45;
    transform: scale(0.85);
  }
}

.digest-scroll {
  flex: 1;
  overflow-y: auto;
  padding: 20px 16px 32px;
}

.digest-container {
  max-width: 760px;
  margin: 0 auto;
}

.assistant-card {
  padding: 18px;
  border-radius: var(--radius-lg);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.card-title {
  margin: 0;
  font-size: 1.05rem;
  font-weight: 700;
  white-space: nowrap;
}

.card-subtitle {
  margin: 2px 0 0;
  font-size: 0.9rem;
  color: var(--text-secondary);
  line-height: 1.5;
}

.ask-suggestions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.ask-chip {
  padding: 5px 11px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
  font-size: 0.84rem;
}

.ask-chip:hover {
  border-color: var(--border-strong);
  color: var(--text-primary);
}

.ask-error {
  margin: 0;
  color: var(--status-danger);
  font-size: 0.92rem;
}

.ask-answer-text {
  margin: 0;
  font-size: 0.98rem;
  line-height: 1.55;
  white-space: pre-line;
}

.digest-subsection {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.section-label {
  font-size: 0.75rem;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--text-muted);
}

.sources-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(210px, 1fr));
  gap: 8px;
}

.source-card {
  text-align: left;
  padding: 10px 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  display: flex;
  flex-direction: column;
  gap: 4px;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.source-card:hover {
  border-color: var(--accent-primary);
  background: var(--bg-surface-hover);
}

.source-top {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--text-primary);
}

.source-num {
  color: var(--accent-primary-text);
  flex-shrink: 0;
}

.source-title {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.source-arrow {
  flex-shrink: 0;
  color: var(--text-muted);
}

.source-date {
  font-size: 0.74rem;
  color: var(--text-muted);
}

.source-snippet {
  font-size: 0.84rem;
  color: var(--text-secondary);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.digest-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}

.digest-controls {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.digest-period-tabs {
  display: inline-flex;
  gap: 4px;
}

.digest-period-btn {
  padding: 4px 9px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
  font-size: 0.76rem;
  font-weight: 500;
  white-space: nowrap;
}

.digest-period-btn--active {
  border-color: var(--accent-primary);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-weight: 600;
}

.icon-refresh-btn {
  width: 30px;
  height: 30px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  color: var(--text-secondary);
  display: grid;
  place-items: center;
}

.digest-skeleton {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.digest-skeleton-lines {
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.digest-stats-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

@media (min-width: 560px) {
  .digest-stats-grid {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}

.digest-stat {
  padding: 10px 12px;
  border-radius: var(--radius-md);
  background: var(--bg-canvas);
  border: 1px solid var(--border-subtle);
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.digest-stat-val {
  font-size: 1.15rem;
  font-weight: 700;
  color: var(--text-primary);
}

.digest-stat-label {
  font-size: 0.74rem;
  color: var(--text-muted);
  white-space: nowrap;
}

.digest-tasks-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.digest-task-btn {
  text-align: left;
  padding: 8px 11px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.digest-task-btn:hover {
  border-color: var(--accent-primary);
  background: var(--bg-surface-hover);
}

.digest-task-text {
  font-size: 0.92rem;
  color: var(--text-primary);
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.digest-task-note {
  font-size: 0.74rem;
  color: var(--text-muted);
  flex-shrink: 0;
  max-width: 120px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.spin-icon {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}
</style>
