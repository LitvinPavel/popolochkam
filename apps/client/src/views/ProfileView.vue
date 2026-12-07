<script setup lang="ts">
import { computed, onMounted, shallowRef } from 'vue'
import { useRouter } from 'vue-router'
import { Check, LogOut, Moon, RefreshCw, Sparkles, Sun, User } from 'lucide-vue-next'
import SyncBadge from '@/components/common/SyncBadge.vue'
import SpacesSection from '@/components/profile/SpacesSection.vue'
import { usePwaUpdate } from '@/composables/usePwaUpdate'
import { useTheme } from '@/composables/useTheme'
import { ApiSyncTransport } from '@/services/sync/ApiSyncTransport'
import { useAuthStore } from '@/stores/authStore'
import { useNotesStore } from '@/stores/notesStore'
import { useSpacesStore } from '@/stores/spacesStore'

const router = useRouter()
const authStore = useAuthStore()
const notesStore = useNotesStore()
const spacesStore = useSpacesStore()
const { theme, setTheme } = useTheme()
const { isUpdating, applyUpdateAndClearCache } = usePwaUpdate()

const instructions = shallowRef('')
const enabled = shallowRef(true)
const initialInstructions = shallowRef('')
const initialEnabled = shallowRef(true)
const loading = shallowRef(false)
const loadFailed = shallowRef(false)
const saving = shallowRef(false)
const savedOk = shallowRef(false)
const errorText = shallowRef<string | null>(null)

const isDirty = computed(
  () =>
    instructions.value.trim() !== initialInstructions.value ||
    enabled.value !== initialEnabled.value
)

const LOCAL_PROFILE_KEY = 'popolochkam_ai_profile_v1'

function createTransport(): ApiSyncTransport | null {
  const baseUrl = (
    import.meta.env.VITE_API_BASE_URL || (import.meta.env.PROD ? '/api' : '')
  ).trim()
  if (!baseUrl) return null
  return new ApiSyncTransport({
    baseUrl,
    token: import.meta.env.VITE_API_TOKEN ?? '',
    getToken: () => authStore.getValidAccessToken()
  })
}

async function loadProfile() {
  errorText.value = null
  loadFailed.value = false
  const transport = createTransport()
  if (!transport) {
    try {
      const raw = localStorage.getItem(LOCAL_PROFILE_KEY)
      if (raw) {
        const parsed = JSON.parse(raw) as { ai_instructions?: string; ai_instructions_enabled?: boolean }
        instructions.value = parsed.ai_instructions ?? ''
        enabled.value = parsed.ai_instructions_enabled ?? true
        initialInstructions.value = instructions.value.trim()
        initialEnabled.value = enabled.value
      }
    } catch {
      // ignore local storage error
    }
    return
  }

  loading.value = true
  try {
    const profile = await transport.getProfile()
    instructions.value = profile.ai_instructions
    enabled.value = profile.ai_instructions_enabled
    initialInstructions.value = profile.ai_instructions.trim()
    initialEnabled.value = profile.ai_instructions_enabled
  } catch (err) {
    loadFailed.value = true
    errorText.value = err instanceof Error ? err.message : 'Не удалось загрузить профиль'
  } finally {
    loading.value = false
  }
}

async function saveProfile() {
  if (loadFailed.value) return
  errorText.value = null
  savedOk.value = false
  const payload = {
    ai_instructions: instructions.value.trim(),
    ai_instructions_enabled: enabled.value
  }

  const transport = createTransport()
  if (!transport) {
    localStorage.setItem(LOCAL_PROFILE_KEY, JSON.stringify(payload))
    initialInstructions.value = payload.ai_instructions
    initialEnabled.value = payload.ai_instructions_enabled
    savedOk.value = true
    setTimeout(() => {
      savedOk.value = false
    }, 2000)
    return
  }

  saving.value = true
  try {
    const updated = await transport.updateProfile(payload)
    instructions.value = updated.ai_instructions
    enabled.value = updated.ai_instructions_enabled
    initialInstructions.value = updated.ai_instructions.trim()
    initialEnabled.value = updated.ai_instructions_enabled
    savedOk.value = true
    setTimeout(() => {
      savedOk.value = false
    }, 2000)
  } catch (err) {
    errorText.value = err instanceof Error ? err.message : 'Не удалось сохранить инструкции'
  } finally {
    saving.value = false
  }
}

async function handleForceRefresh() {
  await notesStore.triggerSyncNow()
  await applyUpdateAndClearCache()
}

async function handleLogout() {
  await authStore.signOut()
  await notesStore.onAuthSignedOut()
  spacesStore.reset()
  await router.replace('/login')
}

onMounted(() => {
  void loadProfile()
  void spacesStore.loadSpaces()
})
</script>

<template>
  <main class="profile-page">
    <section class="profile-card">
      <header class="card-header">
        <div class="card-title-row">
          <User :size="18" />
          <h1 class="card-title">Профиль и настройки</h1>
        </div>
      </header>

      <div class="account-block">
        <span class="account-label">Аккаунт</span>
        <div class="account-line">
          <span class="account-email">
            {{ authStore.userEmail || 'Локальный режим' }}
          </span>
          <button
            v-if="authStore.isAuthEnabled && authStore.isAuthenticated"
            type="button"
            class="btn-outline btn-outline--danger"
            @click="handleLogout"
          >
            <LogOut :size="15" />
            <span>Выйти</span>
          </button>
        </div>
      </div>

      <div class="prefs-row">
        <div class="pref-item">
          <span class="account-label">Синхронизация</span>
          <SyncBadge
            :health="notesStore.syncHealth"
            :pending-count="notesStore.pendingCount"
            :error-message="notesStore.lastSyncError"
            @sync-click="notesStore.triggerSyncNow()"
          />
        </div>

        <div class="pref-item">
          <span class="account-label">Приложение</span>
          <button
            type="button"
            class="btn-outline"
            :disabled="isUpdating"
            title="Синхронизировать, очистить кэш и загрузить свежую версию"
            @click="handleForceRefresh"
          >
            <RefreshCw :size="14" :class="{ 'spin-icon': isUpdating }" />
            <span>{{ isUpdating ? 'Обновление…' : 'Обновить и сбросить кэш' }}</span>
          </button>
        </div>

        <div class="pref-item">
          <span class="account-label">Тема оформления</span>
          <div class="theme-segmented" role="group" aria-label="Тема оформления">
            <button
              type="button"
              class="theme-seg-btn"
              :class="{ 'theme-seg-btn--active': theme === 'light' }"
              @click="setTheme('light')"
            >
              <Sun :size="14" />
              <span>Светлая</span>
            </button>
            <button
              type="button"
              class="theme-seg-btn"
              :class="{ 'theme-seg-btn--active': theme === 'dark' }"
              @click="setTheme('dark')"
            >
              <Moon :size="14" />
              <span>Тёмная</span>
            </button>
          </div>
        </div>
      </div>
    </section>

    <SpacesSection v-if="spacesStore.isSupported && authStore.isAuthenticated" />

    <section class="profile-card">
      <header class="card-header card-header--between">
        <div class="card-title-row">
          <Sparkles :size="18" class="accent-icon" />
          <div>
            <h2 class="card-title">Мои инструкции для AI</h2>
            <p class="card-subtitle">
              Свободный контекст о сфере деятельности, проектах и правилах разбора заметок
            </p>
          </div>
        </div>

        <label class="toggle-switch" :title="enabled ? 'Инструкции включены' : 'Инструкции выключены'">
          <span class="toggle-state-text">{{ enabled ? 'Вкл' : 'Выкл' }}</span>
          <input v-model="enabled" type="checkbox" class="toggle-input" :disabled="loadFailed" />
          <span class="toggle-track" />
        </label>
      </header>

      <textarea
        v-model="instructions"
        rows="8"
        maxlength="4000"
        class="instructions-textarea"
        :disabled="loading || loadFailed"
        placeholder="Например: Сфера — дизайн и разработка интерфейсов. В заметках часто встречаются рабочие термины и названия проектов. Задачи формулировать кратко, в инфинитиве. Предпочтительные теги: работа, проект, дом, покупки, идеи."
      />

      <div class="instructions-footer">
        <span class="char-counter">{{ instructions.length }} / 4000</span>

        <div class="save-group">
          <button
            v-if="loadFailed"
            type="button"
            class="btn-outline"
            :disabled="loading"
            @click="loadProfile"
          >
            <RefreshCw :size="14" :class="{ 'spin-icon': loading }" />
            <span>Повторить загрузку</span>
          </button>

          <span v-if="errorText" class="error-inline">{{ errorText }}</span>
          <span v-else-if="savedOk" class="saved-inline">
            <Check :size="15" />
            <span>Сохранено</span>
          </span>

          <button
            type="button"
            class="btn-primary"
            :disabled="saving || loading || loadFailed || !isDirty"
            @click="saveProfile"
          >
            {{ saving ? 'Сохранение…' : 'Сохранить инструкции' }}
          </button>
        </div>
      </div>
    </section>
  </main>
</template>

<style scoped>
.profile-page {
  max-width: 760px;
  margin: 0 auto;
  padding: 20px 16px 32px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.profile-card {
  padding: 20px;
  border-radius: var(--radius-lg);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.card-header {
  display: flex;
  align-items: flex-start;
  gap: 12px;
}

.card-header--between {
  justify-content: space-between;
}

.card-title-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.accent-icon {
  color: var(--accent-primary);
  flex-shrink: 0;
}

.card-title {
  margin: 0;
  font-size: 1.1rem;
  font-weight: 700;
}

.card-subtitle {
  margin: 2px 0 0;
  font-size: 0.84rem;
  color: var(--text-secondary);
}

.account-block {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding-top: 12px;
  border-top: 1px solid var(--border-subtle);
}

.account-line {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.prefs-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--border-subtle);
}

.pref-item {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.account-label {
  font-size: 0.75rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--text-muted);
}

.account-email {
  font-size: 0.95rem;
  font-weight: 500;
}

.btn-outline {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-size: 0.85rem;
  font-weight: 500;
}

.btn-outline:hover:not(:disabled) {
  background: var(--bg-surface-hover);
}

.btn-outline:disabled {
  opacity: 0.65;
  cursor: wait;
}

.btn-outline--danger {
  color: var(--status-danger);
  border-color: color-mix(in srgb, var(--status-danger) 40%, transparent);
}

.theme-segmented {
  display: inline-grid;
  grid-template-columns: repeat(2, 1fr);
  padding: 3px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  gap: 3px;
}

.theme-seg-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  padding: 5px 10px;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  font-size: 0.82rem;
  font-weight: 500;
}

.theme-seg-btn--active {
  background: var(--bg-surface);
  color: var(--text-primary);
  box-shadow: var(--shadow-sm);
  font-weight: 600;
}

.toggle-switch {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  flex-shrink: 0;
}

.toggle-state-text {
  font-size: 0.78rem;
  font-weight: 600;
  color: var(--text-secondary);
}

.toggle-input {
  position: absolute;
  opacity: 0;
  width: 0;
  height: 0;
}

.toggle-track {
  width: 44px;
  height: 24px;
  border-radius: var(--radius-full);
  background: var(--border-strong);
  position: relative;
  transition: background-color 0.2s ease;
}

.toggle-track::after {
  content: '';
  position: absolute;
  top: 3px;
  left: 3px;
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: #fff;
  transition: transform 0.2s ease;
}

.toggle-input:checked + .toggle-track {
  background: var(--accent-primary);
}

.toggle-input:checked + .toggle-track::after {
  transform: translateX(20px);
}

.instructions-textarea {
  width: 100%;
  padding: 12px 14px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-strong);
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-size: 0.94rem;
  line-height: 1.55;
  resize: vertical;
}

.instructions-textarea:focus {
  outline: none;
  border-color: var(--accent-primary);
}

.instructions-textarea:disabled {
  opacity: 0.65;
  cursor: not-allowed;
}

.instructions-footer {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.char-counter {
  font-size: 0.78rem;
  color: var(--text-muted);
}

.save-group {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}

.saved-inline {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 0.85rem;
  color: var(--status-success);
  font-weight: 500;
}

.error-inline {
  font-size: 0.85rem;
  color: var(--status-danger);
}

.btn-primary {
  padding: 9px 16px;
  border: none;
  border-radius: var(--radius-md);
  background: var(--accent-primary);
  color: var(--text-on-accent);
  font-size: 0.9rem;
  font-weight: 600;
}

.btn-primary:disabled {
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
