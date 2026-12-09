<script setup lang="ts">
import { ref, shallowRef } from 'vue'
import { AlertCircle, BookOpen, Loader2, Send, Sparkles } from 'lucide-vue-next'
import { ApiSyncTransport } from '@/services/sync/ApiSyncTransport'

interface Props {
  compact?: boolean
}

interface FaqSource {
  title: string
  section: string
  source: string
}

const props = withDefaults(defineProps<Props>(), {
  compact: false
})

const QUICK_QUESTIONS = [
  'Как работает офлайн-режим?',
  'Что происходит с длинными аудиозаписями?',
  'Как пригласить семью в общее пространство?',
  'Где настроить инструкции для AI?'
]

const question = shallowRef('')
const loading = shallowRef(false)
const answer = shallowRef<string | null>(null)
const sources = ref<FaqSource[]>([])
const errorText = shallowRef<string | null>(null)

function getBaseUrl(): string {
  return (import.meta.env.VITE_API_BASE_URL || (import.meta.env.PROD ? '/api' : '')).trim()
}

async function submitQuestion(textOverride?: string) {
  const query = (textOverride ?? question.value).trim()
  if (query.length < 3 || loading.value) {
    if (query.length > 0 && query.length < 3) {
      errorText.value = 'Введите минимум 3 символа'
    }
    return
  }

  if (textOverride) {
    question.value = textOverride
  }

  errorText.value = null
  const baseUrl = getBaseUrl()
  if (!baseUrl) {
    answer.value =
      'Локальный режим без подключения к серверу: ответы AI-помощника доступны при подключённом API.'
    sources.value = []
    return
  }

  loading.value = true
  try {
    const transport = new ApiSyncTransport({ baseUrl })
    const res = await transport.askFaq(query)
    answer.value = res.answer
    sources.value = res.sources
  } catch (err) {
    errorText.value =
      err instanceof Error ? err.message : 'Не удалось получить ответ от помощника'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="faq-box" :class="{ 'faq-box--compact': props.compact }">
    <div class="faq-chips" aria-label="Примеры вопросов">
      <button
        v-for="item in QUICK_QUESTIONS"
        :key="item"
        type="button"
        class="faq-chip"
        :disabled="loading"
        @click="submitQuestion(item)"
      >
        {{ item }}
      </button>
    </div>

    <form class="faq-form" @submit.prevent="submitQuestion()">
      <input
        v-model="question"
        type="text"
        maxlength="400"
        class="faq-input"
        placeholder="Спросите о возможностях, офлайне, AI или пространствах…"
        :disabled="loading"
      />
      <button
        type="submit"
        class="faq-submit"
        :disabled="loading || question.trim().length < 3"
        aria-label="Задать вопрос"
      >
        <Loader2 v-if="loading" :size="16" class="spin-icon" />
        <Send v-else :size="16" />
        <span>Спросить</span>
      </button>
    </form>

    <div v-if="errorText" class="faq-error" role="alert">
      <AlertCircle :size="15" />
      <span>{{ errorText }}</span>
    </div>

    <div v-if="answer" class="faq-answer-card" role="status">
      <div class="faq-answer-head">
        <Sparkles :size="15" class="faq-answer-icon" />
        <span>Ответ помощника</span>
      </div>
      <p class="faq-answer-text">{{ answer }}</p>
      <div v-if="sources.length > 0" class="faq-sources">
        <span class="faq-sources-label">
          <BookOpen :size="13" />
          <span>Разделы справки:</span>
        </span>
        <span v-for="src in sources" :key="`${src.source}-${src.section}`" class="faq-source-pill">
          {{ src.section }}
        </span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.faq-box {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.faq-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.faq-chip {
  padding: 6px 11px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  color: var(--text-secondary);
  font-size: 0.78rem;
  font-weight: 500;
  text-align: left;
  transition: border-color 0.15s ease, color 0.15s ease, background-color 0.15s ease;
}

.faq-chip:hover:not(:disabled) {
  border-color: var(--accent-primary);
  color: var(--text-primary);
  background: var(--accent-primary-soft);
}

.faq-chip:disabled {
  opacity: 0.6;
  cursor: wait;
}

.faq-form {
  display: flex;
  gap: 8px;
}

.faq-input {
  flex: 1;
  min-width: 0;
  padding: 10px 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-strong);
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-size: 0.92rem;
}

.faq-input:focus {
  outline: none;
  border-color: var(--accent-primary);
}

.faq-submit {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 10px 15px;
  border: none;
  border-radius: var(--radius-md);
  background: var(--accent-primary);
  color: var(--text-on-accent);
  font-size: 0.88rem;
  font-weight: 600;
  flex-shrink: 0;
}

.faq-submit:disabled {
  background: var(--bg-surface-muted);
  color: var(--text-muted);
  cursor: not-allowed;
}

.faq-error {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 9px 12px;
  border-radius: var(--radius-md);
  background: var(--status-danger-soft);
  color: var(--status-danger);
  font-size: 0.84rem;
}

.faq-answer-card {
  padding: 14px;
  border-radius: var(--radius-md);
  border: 1px solid color-mix(in srgb, var(--accent-primary) 28%, var(--border-subtle));
  background: color-mix(in srgb, var(--accent-primary-soft) 55%, var(--bg-surface));
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.faq-answer-head {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.78rem;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--accent-primary-text);
}

.faq-answer-icon {
  flex-shrink: 0;
}

.faq-answer-text {
  margin: 0;
  font-size: 0.92rem;
  line-height: 1.55;
  color: var(--text-primary);
  white-space: pre-line;
}

.faq-sources {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  padding-top: 4px;
}

.faq-sources-label {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 0.75rem;
  color: var(--text-muted);
}

.faq-source-pill {
  padding: 2px 8px;
  border-radius: var(--radius-full);
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  font-size: 0.73rem;
  color: var(--text-secondary);
}

.spin-icon {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

@media (max-width: 520px) {
  .faq-form {
    flex-direction: column;
  }

  .faq-submit {
    width: 100%;
  }
}
</style>
