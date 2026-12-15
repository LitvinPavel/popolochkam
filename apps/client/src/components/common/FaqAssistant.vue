<script setup lang="ts">
import { nextTick, ref, shallowRef } from 'vue'
import { AlertCircle, ArrowUp, BookOpen, Loader2, Sparkles } from 'lucide-vue-next'
import { ApiSyncTransport } from '@/services/sync/ApiSyncTransport'
import { humanizeError } from '@/utils/errorMessages'

interface Props {
  /** 'page' stretches as full chat workspace with sticky bottom bar; 'embedded' fits inside a card */
  variant?: 'page' | 'embedded'
}

interface FaqSource {
  title: string
  section: string
  source: string
}

interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  text: string
  sources?: FaqSource[]
  isError?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  variant: 'page'
})

const SUGGESTED_QUESTIONS = [
  'Какие возможности есть у приложения?',
  'Как подключить Telegram и Apple Shortcuts?',
  'Как скачать приложение на Android и экспортировать заметки?',
  'Как пригласить близких в общее пространство?'
]

const question = shallowRef('')
const loading = shallowRef(false)
const messages = ref<ChatMessage[]>([])
const scrollContainer = ref<HTMLElement | null>(null)

function getBaseUrl(): string {
  return (import.meta.env.VITE_API_BASE_URL || (import.meta.env.PROD ? '/api' : '')).trim()
}

async function scrollToBottom() {
  await nextTick()
  if (scrollContainer.value) {
    scrollContainer.value.scrollTop = scrollContainer.value.scrollHeight
  }
}

async function submitQuestion(textOverride?: string) {
  const query = (textOverride ?? question.value).trim()
  if (query.length < 3 || loading.value) return

  question.value = ''
  messages.value.push({
    id: `u-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    role: 'user',
    text: query
  })
  await scrollToBottom()

  const baseUrl = getBaseUrl()
  if (!baseUrl) {
    messages.value.push({
      id: `a-${Date.now()}`,
      role: 'assistant',
      text: 'Сейчас приложение работает в автономном режиме без сервера. Подключите API, чтобы общаться с помощником.'
    })
    await scrollToBottom()
    return
  }

  loading.value = true
  try {
    const transport = new ApiSyncTransport({ baseUrl })
    const res = await transport.askFaq(query)
    messages.value.push({
      id: `a-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      role: 'assistant',
      text: res.answer,
      sources: res.sources
    })
  } catch (err) {
    messages.value.push({
      id: `e-${Date.now()}`,
      role: 'assistant',
      text: humanizeError(err, 'Не удалось получить ответ. Попробуйте ещё раз.'),
      isError: true
    })
  } finally {
    loading.value = false
    await scrollToBottom()
  }
}
</script>

<template>
  <div class="chat-shell" :class="`chat-shell--${props.variant}`">
    <div ref="scrollContainer" class="chat-messages">
      <div v-if="$slots.intro" class="chat-intro-slot">
        <slot name="intro" />
      </div>

      <div v-if="messages.length === 0" class="chat-empty">
        <div class="chat-empty-badge">
          <Sparkles :size="22" />
        </div>
        <h2 class="chat-empty-title">Чем помочь по «По полочкам»?</h2>
        <p class="chat-empty-subtitle">
          Спросите про возможности приложения, каналы захвата, экспорт или общие списки — отвечу по делу.
        </p>

        <div class="chat-suggestions" aria-label="Примеры вопросов">
          <button
            v-for="item in SUGGESTED_QUESTIONS"
            :key="item"
            type="button"
            class="suggestion-card"
            :disabled="loading"
            @click="submitQuestion(item)"
          >
            {{ item }}
          </button>
        </div>
      </div>

      <div v-else class="chat-thread">
        <div
          v-for="msg in messages"
          :key="msg.id"
          class="chat-msg"
          :class="[`chat-msg--${msg.role}`, { 'chat-msg--error': msg.isError }]"
        >
          <div v-if="msg.role === 'assistant'" class="msg-avatar" aria-hidden="true">
            <AlertCircle v-if="msg.isError" :size="15" />
            <Sparkles v-else :size="15" />
          </div>

          <div class="msg-bubble">
            <p class="msg-text">{{ msg.text }}</p>
            <div v-if="msg.sources && msg.sources.length > 0" class="msg-sources">
              <BookOpen :size="12" class="msg-sources-icon" />
              <span
                v-for="src in msg.sources"
                :key="`${msg.id}-${src.source}-${src.section}`"
                class="msg-source-pill"
              >
                {{ src.section }}
              </span>
            </div>
          </div>
        </div>

        <div v-if="loading" class="chat-msg chat-msg--assistant">
          <div class="msg-avatar" aria-hidden="true">
            <Loader2 :size="15" class="spin-icon" />
          </div>
          <div class="msg-bubble msg-bubble--thinking">
            <span>Подбираю ответ…</span>
          </div>
        </div>
      </div>
    </div>

    <div class="chat-composer-wrap">
      <form class="chat-composer" @submit.prevent="submitQuestion()">
        <input
          v-model="question"
          type="text"
          maxlength="400"
          class="chat-input"
          placeholder="Задайте вопрос о приложении…"
          :disabled="loading"
        />
        <button
          type="submit"
          class="chat-send-btn"
          :disabled="loading || question.trim().length < 3"
          aria-label="Отправить вопрос"
        >
          <Loader2 v-if="loading" :size="17" class="spin-icon" />
          <ArrowUp v-else :size="18" />
        </button>
      </form>
    </div>
  </div>
</template>

<style scoped>
.chat-shell {
  display: flex;
  flex-direction: column;
  min-height: 0;
}

.chat-shell--page {
  flex: 1;
  min-height: 0;
  height: 100%;
  background: var(--bg-canvas);
}

.chat-shell--embedded {
  height: 430px;
  border-radius: var(--radius-lg);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  overflow: hidden;
}

.chat-messages {
  flex: 1;
  overflow-y: auto;
  padding: 20px 16px 16px;
  display: flex;
  flex-direction: column;
}

.chat-intro-slot {
  width: 100%;
  max-width: 760px;
  margin: 0 auto 20px;
  flex-shrink: 0;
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
  font-size: 0.88rem;
  line-height: 1.5;
  color: var(--text-secondary);
  max-width: 460px;
}

.chat-suggestions {
  width: 100%;
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
  gap: 8px;
  margin-top: 8px;
}

.suggestion-card {
  padding: 11px 13px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-size: 0.83rem;
  line-height: 1.4;
  text-align: left;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.suggestion-card:hover:not(:disabled) {
  border-color: var(--accent-primary);
  background: var(--accent-primary-soft);
}

.chat-thread {
  width: 100%;
  max-width: 720px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 14px;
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
  max-width: min(600px, 85%);
  padding: 11px 14px;
  border-radius: var(--radius-lg);
  font-size: 0.92rem;
  line-height: 1.55;
}

.chat-msg--user .msg-bubble {
  background: var(--accent-primary);
  color: var(--text-on-accent);
  border-bottom-right-radius: 4px;
}

.chat-msg--assistant .msg-bubble {
  background: var(--bg-canvas);
  border: 1px solid var(--border-subtle);
  color: var(--text-primary);
  border-top-left-radius: 4px;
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

.msg-sources {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 5px;
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px solid var(--border-subtle);
}

.msg-sources-icon {
  color: var(--text-muted);
}

.msg-source-pill {
  padding: 2px 8px;
  border-radius: var(--radius-full);
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  font-size: 0.72rem;
  color: var(--text-secondary);
}

.chat-composer-wrap {
  position: sticky;
  bottom: 0;
  padding: 10px 16px calc(12px + var(--safe-bottom));
  background: color-mix(in srgb, var(--bg-surface) 92%, transparent);
  backdrop-filter: blur(10px);
  -webkit-backdrop-filter: blur(10px);
  border-top: 1px solid var(--border-subtle);
}

.chat-shell--embedded .chat-composer-wrap {
  padding: 10px 12px;
}

.chat-composer {
  max-width: 720px;
  margin: 0 auto;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 6px 6px 14px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-strong);
  background: var(--bg-canvas);
  box-shadow: var(--shadow-sm);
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
  font-size: 0.94rem;
  padding: 6px 0;
}

.chat-send-btn {
  width: 36px;
  height: 36px;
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

.spin-icon {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}
</style>
