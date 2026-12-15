<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { CheckCircle2, Loader2, Users } from 'lucide-vue-next'
import { useNotesStore } from '@/stores/notesStore'
import { useSpacesStore } from '@/stores/spacesStore'
import { humanizeError } from '@/utils/errorMessages'
import type { SpaceInvite } from '@/types/note'

const route = useRoute()
const router = useRouter()
const spacesStore = useSpacesStore()
const notesStore = useNotesStore()

const loading = ref(true)
const accepting = ref(false)
const errorMessage = ref('')
const invite = ref<SpaceInvite | null>(null)
const joined = ref(false)

onMounted(async () => {
  const token = String(route.params.token ?? '').trim()
  if (!token) {
    errorMessage.value = 'Некорректная ссылка-приглашение'
    loading.value = false
    return
  }
  try {
    invite.value = await spacesStore.getInviteInfo(token)
    if (!invite.value) {
      errorMessage.value = 'Приглашения доступны только при подключённом сервере'
    }
  } catch (err) {
    errorMessage.value = humanizeError(err, 'Не удалось загрузить приглашение')
  } finally {
    loading.value = false
  }
})

async function handleAccept() {
  if (!invite.value || accepting.value) return
  accepting.value = true
  errorMessage.value = ''
  try {
    const space = await spacesStore.acceptInvite(invite.value.token)
    joined.value = true
    await notesStore.triggerSyncNow()
    if (space) {
      setTimeout(() => {
        void router.replace('/inbox')
      }, 900)
    }
  } catch (err) {
    errorMessage.value = humanizeError(err, 'Не удалось принять приглашение')
  } finally {
    accepting.value = false
  }
}
</script>

<template>
  <main class="invite-page">
    <section class="invite-card">
      <div class="invite-icon">
        <Users :size="26" />
      </div>

      <div v-if="loading" class="invite-state">
        <Loader2 :size="20" class="spin-icon" />
        <span>Проверяем приглашение…</span>
      </div>

      <template v-else-if="errorMessage">
        <h1 class="invite-title">Приглашение недоступно</h1>
        <p class="invite-sub">{{ errorMessage }}</p>
        <button type="button" class="btn-secondary" @click="router.replace('/inbox')">
          На «Полочки»
        </button>
      </template>

      <template v-else-if="joined">
        <h1 class="invite-title">Вы в пространстве «{{ invite?.space_name }}»</h1>
        <p class="invite-sub invite-sub--ok">
          <CheckCircle2 :size="16" />
          <span>Доступ открыт, переходим к заметкам…</span>
        </p>
      </template>

      <template v-else-if="invite">
        <h1 class="invite-title">Приглашение в «{{ invite.space_name }}»</h1>
        <p class="invite-sub">
          Участник <strong>{{ invite.created_by_label }}</strong> приглашает вас в общее
          пространство для совместных заметок и списков.
        </p>

        <div v-if="invite.already_member" class="invite-actions">
          <p class="invite-note">Вы уже состоите в этом пространстве.</p>
          <button type="button" class="btn-primary" @click="router.replace('/inbox')">
            Открыть «Полочки»
          </button>
        </div>

        <div v-else class="invite-actions">
          <button
            type="button"
            class="btn-primary"
            :disabled="accepting"
            @click="handleAccept"
          >
            {{ accepting ? 'Подключаем…' : 'Присоединиться к пространству' }}
          </button>
          <button type="button" class="btn-secondary" @click="router.replace('/inbox')">
            Отмена
          </button>
        </div>
      </template>
    </section>
  </main>
</template>

<style scoped>
.invite-page {
  min-height: 70dvh;
  display: grid;
  place-items: center;
  padding: 24px 16px;
}

.invite-card {
  width: 100%;
  max-width: 420px;
  padding: 28px 24px;
  border-radius: var(--radius-lg);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  box-shadow: var(--shadow-md);
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 14px;
}

.invite-icon {
  width: 52px;
  height: 52px;
  border-radius: var(--radius-full);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  display: grid;
  place-items: center;
}

.invite-title {
  margin: 0;
  font-size: 1.2rem;
  font-weight: 700;
}

.invite-sub {
  margin: 0;
  font-size: 0.9rem;
  color: var(--text-secondary);
  line-height: 1.45;
}

.invite-sub--ok {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--status-success);
}

.invite-state {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  color: var(--text-secondary);
}

.invite-note {
  margin: 0;
  font-size: 0.85rem;
  color: var(--text-muted);
}

.invite-actions {
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 6px;
}

.btn-primary,
.btn-secondary {
  width: 100%;
  padding: 10px 16px;
  border-radius: var(--radius-md);
  font-size: 0.92rem;
  font-weight: 600;
}

.btn-primary {
  border: none;
  background: var(--accent-primary);
  color: var(--text-on-accent);
}

.btn-secondary {
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface-muted);
  color: var(--text-primary);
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
