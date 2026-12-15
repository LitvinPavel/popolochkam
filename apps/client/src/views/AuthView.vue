<script setup lang="ts">
import { shallowRef } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { AlertCircle, CheckCircle2, Lock, Mail } from 'lucide-vue-next'
import AppLogo from '@/components/common/AppLogo.vue'
import { useAuthStore } from '@/stores/authStore'
import { useNotesStore } from '@/stores/notesStore'
import { useSpacesStore } from '@/stores/spacesStore'
import { humanizeError } from '@/utils/errorMessages'

type AuthMode = 'login' | 'register'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()
const notesStore = useNotesStore()
const spacesStore = useSpacesStore()

const mode = shallowRef<AuthMode>(route.query.mode === 'register' ? 'register' : 'login')
const email = shallowRef('')
const password = shallowRef('')
const loading = shallowRef(false)
const errorText = shallowRef<string | null>(null)
const infoText = shallowRef<string | null>(null)

async function handleSubmit() {
  errorText.value = null
  infoText.value = null

  if (!email.value.trim()) {
    errorText.value = 'Введите email'
    return
  }
  if (password.value.length < 6) {
    errorText.value = 'Пароль должен быть не короче 6 символов'
    return
  }

  loading.value = true
  const rawRedirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/'
  const nextPath = rawRedirect.startsWith('/') ? rawRedirect : '/'
  try {
    if (mode.value === 'login') {
      await authStore.signIn(email.value, password.value)
      await Promise.all([notesStore.onAuthSignedIn(), spacesStore.loadSpaces(true)])
      await router.replace(nextPath)
    } else {
      const res = await authStore.signUp(email.value, password.value)
      if (res.needsConfirmation) {
        infoText.value = 'Аккаунт создан.'
      } else {
        await Promise.all([notesStore.onAuthSignedIn(), spacesStore.loadSpaces(true)])
        await router.replace(nextPath)
      }
    }
  } catch (err) {
    errorText.value = humanizeError(err, 'Не удалось выполнить вход')
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <main class="auth-page">
    <section class="auth-card">
      <div class="auth-brand">
        <AppLogo :size="40" />
        <div>
          <h1 class="auth-title">По полочкам</h1>
          <p class="auth-subtitle">Вход в личный Second Brain</p>
        </div>
      </div>

      <div class="auth-tabs" role="tablist">
        <button
          type="button"
          class="auth-tab"
          :class="{ 'auth-tab--active': mode === 'login' }"
          @click="mode = 'login'"
        >
          Вход
        </button>
        <button
          type="button"
          class="auth-tab"
          :class="{ 'auth-tab--active': mode === 'register' }"
          @click="mode = 'register'"
        >
          Регистрация
        </button>
      </div>

      <form class="auth-form" @submit.prevent="handleSubmit">
        <label class="auth-field">
          <span class="auth-label">Email</span>
          <div class="auth-input-wrap">
            <Mail :size="16" class="auth-input-icon" />
            <input
              v-model="email"
              type="email"
              autocomplete="email"
              placeholder="you@example.com"
              class="auth-input"
              required
            />
          </div>
        </label>

        <label class="auth-field">
          <span class="auth-label">Пароль</span>
          <div class="auth-input-wrap">
            <Lock :size="16" class="auth-input-icon" />
            <input
              v-model="password"
              type="password"
              :autocomplete="mode === 'login' ? 'current-password' : 'new-password'"
              placeholder="Минимум 6 символов"
              class="auth-input"
              required
            />
          </div>
        </label>

        <div v-if="errorText" class="auth-banner auth-banner--error" role="alert">
          <AlertCircle :size="16" />
          <span>{{ errorText }}</span>
        </div>

        <div v-if="infoText" class="auth-banner auth-banner--info" role="status">
          <CheckCircle2 :size="16" />
          <span>{{ infoText }}</span>
        </div>

        <button type="submit" class="auth-submit" :disabled="loading">
          <span>
            {{
              loading
                ? 'Подождите…'
                : mode === 'login'
                  ? 'Войти'
                  : 'Создать аккаунт'
            }}
          </span>
        </button>
      </form>

      <RouterLink to="/welcome" class="auth-back-link">
        ← О приложении и ответы на вопросы
      </RouterLink>
    </section>
  </main>
</template>

<style scoped>
.auth-page {
  min-height: calc(100dvh - 80px);
  display: grid;
  place-items: center;
  padding: 20px 16px;
}

.auth-card {
  width: 100%;
  max-width: 400px;
  padding: 24px;
  border-radius: var(--radius-lg);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.auth-brand {
  display: flex;
  align-items: center;
  gap: 12px;
}

.auth-title {
  margin: 0;
  font-size: 1.25rem;
  font-weight: 700;
}

.auth-subtitle {
  margin: 2px 0 0;
  font-size: 0.85rem;
  color: var(--text-secondary);
}

.auth-tabs {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 4px;
  padding: 4px;
  border-radius: var(--radius-md);
  background: var(--bg-surface-muted);
}

.auth-tab {
  padding: 7px 8px;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  font-size: 0.82rem;
  font-weight: 500;
}

.auth-tab--active {
  background: var(--bg-surface);
  color: var(--text-primary);
  box-shadow: var(--shadow-sm);
  font-weight: 600;
}

.auth-form {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.auth-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.auth-label {
  font-size: 0.8rem;
  font-weight: 600;
  color: var(--text-secondary);
}

.auth-input-wrap {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-strong);
  background: var(--bg-canvas);
}

.auth-input-icon {
  color: var(--text-muted);
  flex-shrink: 0;
}

.auth-input {
  width: 100%;
  padding: 10px 0;
  border: none;
  outline: none;
  background: transparent;
  color: var(--text-primary);
  font-size: 0.95rem;
}

.auth-banner {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  border-radius: var(--radius-md);
  font-size: 0.85rem;
}

.auth-banner--error {
  background: var(--status-danger-soft);
  color: var(--status-danger);
}

.auth-banner--info {
  background: var(--status-success-soft);
  color: var(--status-success);
}

.auth-submit {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 11px 16px;
  border: none;
  border-radius: var(--radius-md);
  background: var(--accent-primary);
  color: var(--text-on-accent);
  font-size: 0.95rem;
  font-weight: 600;
}

.auth-submit:disabled {
  opacity: 0.65;
  cursor: wait;
}

.auth-back-link {
  text-align: center;
  font-size: 0.84rem;
  color: var(--accent-primary-text);
  text-decoration: none;
  font-weight: 500;
}

.auth-back-link:hover {
  text-decoration: underline;
}
</style>
