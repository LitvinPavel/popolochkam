<script setup lang="ts">
import { ref, shallowRef } from 'vue'
import {
  Check,
  ChevronDown,
  ChevronUp,
  Copy,
  Link2,
  Loader2,
  LogOut,
  Plus,
  Sparkles,
  Trash2,
  UserMinus,
  Users
} from 'lucide-vue-next'
import { useAuthStore } from '@/stores/authStore'
import { useSpacesStore } from '@/stores/spacesStore'
import type { Space, SpaceInvite } from '@/types/note'

const authStore = useAuthStore()
const spacesStore = useSpacesStore()

const showCreateForm = shallowRef(false)
const newName = shallowRef('')
const newHint = shallowRef('')
const creating = shallowRef(false)
const createError = shallowRef('')

const expandedSpaceId = shallowRef<string | null>(null)
const loadingMembersFor = shallowRef<string | null>(null)
const editNameBySpace = ref<Record<string, string>>({})
const editHintBySpace = ref<Record<string, string>>({})
const savingSpaceId = shallowRef<string | null>(null)
const spaceSavedId = shallowRef<string | null>(null)
const spaceErrorBySpace = ref<Record<string, string>>({})

const inviteEmailBySpace = ref<Record<string, string>>({})
const creatingInviteFor = shallowRef<string | null>(null)
const activeInviteBySpace = ref<Record<string, SpaceInvite>>({})
const copiedInviteId = shallowRef<string | null>(null)

const confirmDeleteSpaceId = shallowRef<string | null>(null)
let deleteTimer: ReturnType<typeof setTimeout> | null = null

async function handleCreateSpace() {
  const name = newName.value.trim()
  if (!name || creating.value) return
  creating.value = true
  createError.value = ''
  try {
    const created = await spacesStore.createSpace(name, newHint.value.trim())
    newName.value = ''
    newHint.value = ''
    showCreateForm.value = false
    if (created) {
      await toggleExpand(created)
    }
  } catch (err) {
    createError.value = err instanceof Error ? err.message : 'Не удалось создать пространство'
  } finally {
    creating.value = false
  }
}

async function toggleExpand(space: Space) {
  if (expandedSpaceId.value === space.id) {
    expandedSpaceId.value = null
    return
  }
  expandedSpaceId.value = space.id
  editNameBySpace.value[space.id] = space.name
  editHintBySpace.value[space.id] = space.ai_routing_hint ?? ''
  spaceErrorBySpace.value[space.id] = ''

  loadingMembersFor.value = space.id
  try {
    await spacesStore.loadMembers(space.id)
  } catch {
    // ignore load error
  } finally {
    loadingMembersFor.value = null
  }
}

async function handleSaveSpace(space: Space) {
  const name = (editNameBySpace.value[space.id] ?? '').trim()
  if (!name || savingSpaceId.value) return
  savingSpaceId.value = space.id
  spaceErrorBySpace.value[space.id] = ''
  try {
    await spacesStore.updateSpace(space.id, {
      name,
      ai_routing_hint: (editHintBySpace.value[space.id] ?? '').trim()
    })
    spaceSavedId.value = space.id
    setTimeout(() => {
      if (spaceSavedId.value === space.id) spaceSavedId.value = null
    }, 1800)
  } catch (err) {
    spaceErrorBySpace.value[space.id] =
      err instanceof Error ? err.message : 'Не удалось сохранить изменения'
  } finally {
    savingSpaceId.value = null
  }
}

async function handleCreateInvite(spaceId: string) {
  if (creatingInviteFor.value) return
  creatingInviteFor.value = spaceId
  spaceErrorBySpace.value[spaceId] = ''
  try {
    const email = (inviteEmailBySpace.value[spaceId] ?? '').trim() || undefined
    const invite = await spacesStore.createInvite(spaceId, email)
    if (invite) {
      activeInviteBySpace.value = { ...activeInviteBySpace.value, [spaceId]: invite }
      inviteEmailBySpace.value[spaceId] = ''
    }
  } catch (err) {
    spaceErrorBySpace.value[spaceId] =
      err instanceof Error ? err.message : 'Не удалось создать ссылку-приглашение'
  } finally {
    creatingInviteFor.value = null
  }
}

function fullInviteUrl(invite: SpaceInvite): string {
  if (typeof window === 'undefined') return invite.invite_path
  return `${window.location.origin}${invite.invite_path}`
}

async function copyInviteLink(invite: SpaceInvite) {
  await navigator.clipboard?.writeText(fullInviteUrl(invite))
  copiedInviteId.value = invite.id
  setTimeout(() => {
    if (copiedInviteId.value === invite.id) copiedInviteId.value = null
  }, 1800)
}

async function handleRemoveMember(spaceId: string, userId: string) {
  spaceErrorBySpace.value[spaceId] = ''
  try {
    await spacesStore.removeMember(spaceId, userId)
    if (userId === authStore.userId && expandedSpaceId.value === spaceId) {
      expandedSpaceId.value = null
    }
  } catch (err) {
    spaceErrorBySpace.value[spaceId] =
      err instanceof Error ? err.message : 'Не удалось обновить состав участников'
  }
}

async function handleDeleteSpace(spaceId: string) {
  if (confirmDeleteSpaceId.value !== spaceId) {
    confirmDeleteSpaceId.value = spaceId
    if (deleteTimer) clearTimeout(deleteTimer)
    deleteTimer = setTimeout(() => {
      confirmDeleteSpaceId.value = null
    }, 3500)
    return
  }
  confirmDeleteSpaceId.value = null
  if (deleteTimer) {
    clearTimeout(deleteTimer)
    deleteTimer = null
  }
  try {
    await spacesStore.deleteSpace(spaceId)
    if (expandedSpaceId.value === spaceId) expandedSpaceId.value = null
  } catch (err) {
    spaceErrorBySpace.value[spaceId] =
      err instanceof Error ? err.message : 'Не удалось удалить пространство'
  }
}
</script>

<template>
  <section class="profile-card">
    <header class="card-header card-header--between">
      <div class="card-title-row">
        <Users :size="18" class="accent-icon" />
        <div>
          <h2 class="card-title">Общие пространства</h2>
          <p class="card-subtitle">
            Совместные полочки и списки с семьёй или командой
          </p>
        </div>
      </div>

      <button
        type="button"
        class="btn-outline"
        @click="showCreateForm = !showCreateForm"
      >
        <Plus :size="14" />
        <span>Создать</span>
      </button>
    </header>

    <form v-if="showCreateForm" class="create-form" @submit.prevent="handleCreateSpace">
      <label class="field">
        <span class="field-label">Название пространства</span>
        <input
          v-model="newName"
          type="text"
          maxlength="120"
          class="field-input"
          placeholder="Например: Семья, Покупки, Проект X"
          required
        />
      </label>

      <label class="field">
        <span class="field-label">
          <Sparkles :size="12" />
          Подсказка для AI-маршрутизации (необязательно)
        </span>
        <input
          v-model="newHint"
          type="text"
          maxlength="1000"
          class="field-input"
          placeholder="Например: продукты, бытовые дела, планы на выходные"
        />
      </label>

      <p v-if="createError" class="error-inline">{{ createError }}</p>

      <div class="form-actions">
        <button type="submit" class="btn-primary" :disabled="creating || !newName.trim()">
          {{ creating ? 'Создание…' : 'Создать пространство' }}
        </button>
        <button type="button" class="btn-outline" @click="showCreateForm = false">
          Отмена
        </button>
      </div>
    </form>

    <div v-if="spacesStore.loading && spacesStore.spaces.length === 0" class="empty-spaces">
      <Loader2 :size="16" class="spin-icon" />
      <span>Загрузка пространств…</span>
    </div>

    <div v-else-if="spacesStore.spaces.length === 0" class="empty-spaces">
      <span>У вас пока нет общих пространств. Создайте первое или перейдите по ссылке-приглашению.</span>
    </div>

    <div v-else class="spaces-list">
      <article v-for="space in spacesStore.spaces" :key="space.id" class="space-item">
        <button type="button" class="space-summary" @click="toggleExpand(space)">
          <div class="space-info">
            <span class="space-name">{{ space.name }}</span>
            <span class="space-meta">
              {{ space.role === 'owner' ? 'Владелец' : 'Участник' }} · {{ space.member_count }}
              {{ space.member_count === 1 ? 'участник' : space.member_count < 5 ? 'участника' : 'участников' }}
            </span>
          </div>
          <ChevronUp v-if="expandedSpaceId === space.id" :size="16" class="space-chevron" />
          <ChevronDown v-else :size="16" class="space-chevron" />
        </button>

        <div v-if="expandedSpaceId === space.id" class="space-details">
          <div v-if="space.role === 'owner'" class="space-edit-block">
            <label class="field">
              <span class="field-label">Название</span>
              <input
                v-model="editNameBySpace[space.id]"
                type="text"
                maxlength="120"
                class="field-input"
              />
            </label>

            <label class="field">
              <span class="field-label">Подсказка для AI</span>
              <input
                v-model="editHintBySpace[space.id]"
                type="text"
                maxlength="1000"
                class="field-input"
                placeholder="Какие заметки автоматически отправлять сюда"
              />
            </label>

            <div class="form-actions">
              <button
                type="button"
                class="btn-primary btn-sm"
                :disabled="savingSpaceId === space.id || !(editNameBySpace[space.id] ?? '').trim()"
                @click="handleSaveSpace(space)"
              >
                {{ savingSpaceId === space.id ? 'Сохранение…' : 'Сохранить' }}
              </button>
              <span v-if="spaceSavedId === space.id" class="saved-inline">
                <Check :size="14" />
                <span>Сохранено</span>
              </span>
            </div>
          </div>

          <div class="members-block">
            <span class="field-label">Участники</span>
            <div v-if="loadingMembersFor === space.id" class="members-loading">
              <Loader2 :size="14" class="spin-icon" />
              <span>Загружаем участников…</span>
            </div>
            <ul v-else class="members-list">
              <li
                v-for="member in spacesStore.membersBySpace[space.id] ?? []"
                :key="member.user_id"
                class="member-row"
              >
                <div class="member-info">
                  <span class="member-label">{{ member.label }}</span>
                  <span v-if="member.email" class="member-email">{{ member.email }}</span>
                </div>
                <div class="member-actions">
                  <span class="role-badge">
                    {{ member.role === 'owner' ? 'Владелец' : 'Участник' }}
                  </span>
                  <button
                    v-if="space.role === 'owner' && member.role !== 'owner'"
                    type="button"
                    class="icon-btn icon-btn--danger"
                    title="Удалить участника"
                    @click="handleRemoveMember(space.id, member.user_id)"
                  >
                    <UserMinus :size="14" />
                  </button>
                </div>
              </li>
            </ul>
          </div>

          <div v-if="space.role === 'owner'" class="invite-block">
            <span class="field-label">Пригласить по ссылке</span>
            <div class="invite-row">
              <input
                v-model="inviteEmailBySpace[space.id]"
                type="email"
                class="field-input"
                placeholder="Email участника (необязательно)"
              />
              <button
                type="button"
                class="btn-outline"
                :disabled="creatingInviteFor === space.id"
                @click="handleCreateInvite(space.id)"
              >
                <Link2 :size="14" />
                <span>{{ creatingInviteFor === space.id ? 'Создаём…' : 'Создать ссылку' }}</span>
              </button>
            </div>

            <div v-if="activeInviteBySpace[space.id]" class="invite-result">
              <input
                type="text"
                readonly
                class="invite-url-input"
                :value="fullInviteUrl(activeInviteBySpace[space.id])"
                @focus="($event.target as HTMLInputElement).select()"
              />
              <button
                type="button"
                class="btn-outline"
                @click="copyInviteLink(activeInviteBySpace[space.id])"
              >
                <Check v-if="copiedInviteId === activeInviteBySpace[space.id].id" :size="14" />
                <Copy v-else :size="14" />
                <span>
                  {{ copiedInviteId === activeInviteBySpace[space.id].id ? 'Скопировано' : 'Копировать' }}
                </span>
              </button>
            </div>
          </div>

          <p v-if="spaceErrorBySpace[space.id]" class="error-inline">
            {{ spaceErrorBySpace[space.id] }}
          </p>

          <div class="space-danger-row">
            <button
              v-if="space.role === 'owner'"
              type="button"
              class="btn-outline btn-outline--danger"
              @click="handleDeleteSpace(space.id)"
            >
              <Trash2 :size="14" />
              <span>
                {{ confirmDeleteSpaceId === space.id ? 'Точно удалить пространство?' : 'Удалить пространство' }}
              </span>
            </button>
            <button
              v-else-if="authStore.userId"
              type="button"
              class="btn-outline btn-outline--danger"
              @click="handleRemoveMember(space.id, authStore.userId)"
            >
              <LogOut :size="14" />
              <span>Выйти из пространства</span>
            </button>
          </div>
        </div>
      </article>
    </div>
  </section>
</template>

<style scoped>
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

.create-form {
  padding: 14px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.field-label {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 0.75rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--text-muted);
}

.field-input {
  width: 100%;
  padding: 8px 11px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-strong);
  background: var(--bg-surface);
  color: var(--text-primary);
  font-size: 0.9rem;
}

.field-input:focus {
  outline: none;
  border-color: var(--accent-primary);
}

.form-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.empty-spaces {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 14px;
  border-radius: var(--radius-md);
  border: 1px dashed var(--border-strong);
  color: var(--text-secondary);
  font-size: 0.88rem;
}

.spaces-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.space-item {
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  overflow: hidden;
}

.space-summary {
  width: 100%;
  padding: 12px 14px;
  border: none;
  background: transparent;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  text-align: left;
  color: var(--text-primary);
}

.space-summary:hover {
  background: var(--bg-surface-hover);
}

.space-info {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.space-name {
  font-size: 0.96rem;
  font-weight: 600;
}

.space-meta {
  font-size: 0.78rem;
  color: var(--text-muted);
}

.space-chevron {
  color: var(--text-muted);
  flex-shrink: 0;
}

.space-details {
  padding: 14px;
  border-top: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.space-edit-block,
.members-block,
.invite-block {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.members-loading {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 0.84rem;
  color: var(--text-secondary);
}

.members-list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.member-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 7px 10px;
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  border: 1px solid var(--border-subtle);
}

.member-info {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.member-label {
  font-size: 0.88rem;
  font-weight: 600;
}

.member-email {
  font-size: 0.76rem;
  color: var(--text-muted);
  overflow: hidden;
  text-overflow: ellipsis;
}

.member-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.role-badge {
  padding: 2px 8px;
  border-radius: var(--radius-full);
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
  font-size: 0.72rem;
  font-weight: 600;
}

.icon-btn {
  width: 28px;
  height: 28px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  display: grid;
  place-items: center;
}

.icon-btn--danger:hover {
  color: var(--status-danger);
  border-color: var(--status-danger);
}

.invite-row,
.invite-result {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.invite-row .field-input,
.invite-url-input {
  flex: 1;
  min-width: 180px;
}

.invite-url-input {
  padding: 7px 10px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  color: var(--text-secondary);
  font-size: 0.82rem;
  font-family: var(--font-mono);
}

.space-danger-row {
  padding-top: 8px;
  border-top: 1px solid var(--border-subtle);
  display: flex;
  justify-content: flex-end;
}

.btn-primary {
  padding: 8px 15px;
  border: none;
  border-radius: var(--radius-md);
  background: var(--accent-primary);
  color: var(--text-on-accent);
  font-size: 0.88rem;
  font-weight: 600;
}

.btn-primary.btn-sm {
  padding: 6px 12px;
  font-size: 0.84rem;
}

.btn-primary:disabled {
  background: var(--bg-surface-muted);
  color: var(--text-muted);
  cursor: not-allowed;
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
  font-size: 0.84rem;
  font-weight: 500;
  flex-shrink: 0;
}

.btn-outline:hover:not(:disabled) {
  background: var(--bg-surface-hover);
}

.btn-outline--danger {
  color: var(--status-danger);
  border-color: color-mix(in srgb, var(--status-danger) 40%, transparent);
}

.saved-inline {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 0.84rem;
  color: var(--status-success);
  font-weight: 500;
}

.error-inline {
  margin: 0;
  font-size: 0.84rem;
  color: var(--status-danger);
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
