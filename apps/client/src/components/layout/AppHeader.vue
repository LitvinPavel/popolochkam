<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { Bell, Brain, CheckCheck, CheckSquare, Lightbulb, LogOut, Mic, Moon, Settings, Sparkles, Sun } from 'lucide-vue-next'
import AppLogo from '@/components/common/AppLogo.vue'
import SyncBadge from '@/components/common/SyncBadge.vue'
import { useSettingsDrawer } from '@/composables/useSettingsDrawer'
import type { ThemeMode } from '@/composables/useTheme'
import { useAuthStore } from '@/stores/authStore'
import { useNotificationsStore } from '@/stores/notificationsStore'
import { useSpacesStore } from '@/stores/spacesStore'
import type { Note, SyncHealth } from '@/types/note'
import { formatRecordedAt } from '@/utils/formatters'

interface Props {
  health: SyncHealth
  pendingCount: number
  pendingNotes?: Note[]
  lastSyncError?: string | null
  theme: ThemeMode
  showLogout?: boolean
  userEmail?: string
}

interface Emits {
  toggleTheme: []
  syncNow: []
  logout: []
}

defineProps<Props>()
const emit = defineEmits<Emits>()

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()
const notificationsStore = useNotificationsStore()
const spacesStore = useSpacesStore()
const { open: openSettingsDrawer } = useSettingsDrawer()

const notifOpen = ref(false)
const isHeaderHidden = ref(false)
const lastScrollMap = new WeakMap<EventTarget, number>()

function onAnyScroll(event: Event) {
  const target = event.target
  if (!target) return
  let currentTop = 0
  if (target === document || target === window || target === document.documentElement || target === document.body) {
    currentTop = window.scrollY || document.documentElement.scrollTop || 0
  } else if (target instanceof HTMLElement) {
    if (target.scrollHeight <= target.clientHeight + 24) return
    currentTop = target.scrollTop
  } else {
    return
  }

  const key = (target === document || target === window) ? window : target
  const prevTop = lastScrollMap.get(key) ?? currentTop
  const delta = currentTop - prevTop
  lastScrollMap.set(key, currentTop)

  if (currentTop < 32) {
    isHeaderHidden.value = false
    return
  }
  if (notifOpen.value) {
    isHeaderHidden.value = false
    return
  }
  if (delta > 8 && currentTop > 56) {
    isHeaderHidden.value = true
  } else if (delta < -8) {
    isHeaderHidden.value = false
  }
}

watch(
  () => route.fullPath,
  () => {
    isHeaderHidden.value = false
  }
)

onMounted(() => {
  window.addEventListener('scroll', onAnyScroll, { passive: true, capture: true })
})

onUnmounted(() => {
  window.removeEventListener('scroll', onAnyScroll, { capture: true } as EventListenerOptions)
})

const isPublicRoute = computed(
  () => route.path === '/login' || route.path === '/welcome'
)

const showBell = computed(
  () =>
    !isPublicRoute.value &&
    (spacesStore.spaces.length > 0 || notificationsStore.items.length > 0)
)

const navLinks = computed(() => [
  { to: '/', label: 'Запись', icon: Mic, badge: 0 },
  { to: '/tasks', label: 'Дела', icon: CheckSquare, badge: 0 },
  { to: '/ideas', label: 'Идеи', icon: Lightbulb, badge: 0 },
  { to: '/assistant', label: 'Ассистент', icon: Sparkles, badge: 0 },
  ...(authStore.isSuperadmin
    ? [{ to: '/brain', label: 'Brain', icon: Brain, badge: 0 }]
    : [])
])

function actionLabel(action: string): string {
  switch (action) {
    case 'created':
      return 'добавил(а) заметку'
    case 'append':
      return 'дополнил(а) заметку'
    case 'edited':
      return 'изменил(а) заметку'
    case 'action_added':
      return 'добавил(а) задачу'
    case 'action_completed':
      return 'выполнил(а) задачу'
    case 'action_reopened':
      return 'вернул(а) задачу в работу'
    default:
      return 'обновил(а) заметку'
  }
}

function handleNotificationClick(id: string, noteId: string) {
  notificationsStore.markRead(id)
  notifOpen.value = false
  void router.push({ name: 'note-detail', params: { id: noteId } })
}
</script>

<template>
  <header class="app-header" :class="{ 'app-header--hidden': isHeaderHidden && !isPublicRoute }">
    <div class="header-inner">
      <RouterLink to="/" class="brand" aria-label="По полочкам" title="По полочкам">
        <AppLogo :size="34" />
      </RouterLink>

      <nav v-if="!isPublicRoute" class="desktop-nav" aria-label="Основная навигация">
        <RouterLink
          v-for="item in navLinks"
          :key="item.to"
          :to="item.to"
          class="nav-pill"
          :class="{
            'nav-pill--active':
              item.to === '/ideas'
                ? route.path === '/ideas' || route.path.startsWith('/inbox/')
                : item.to === '/tasks'
                  ? route.path === '/tasks' || route.path.startsWith('/tasks/')
                  : route.path === item.to
          }"
        >
          <component :is="item.icon" :size="16" />
          <span>{{ item.label }}</span>
          <span v-if="item.badge > 0" class="nav-count">{{ item.badge }}</span>
        </RouterLink>

        <button
          type="button"
          class="nav-pill nav-pill-btn"
          :class="{ 'nav-pill--active': route.path.startsWith('/settings') }"
          @click="openSettingsDrawer()"
        >
          <Settings :size="16" />
          <span>Настройки</span>
        </button>
      </nav>

      <div class="header-actions">
        <SyncBadge
          v-if="!isPublicRoute"
          :health="health"
          :pending-count="pendingCount"
          :pending-notes="pendingNotes"
          :error-message="lastSyncError"
          compact
          @sync-click="emit('syncNow')"
        />

        <div v-if="showBell" class="notif-wrap">
          <button
            type="button"
            class="icon-btn notif-btn"
            title="Уведомления совместных пространств"
            aria-label="Уведомления"
            :aria-expanded="notifOpen"
            @click="notifOpen = !notifOpen"
          >
            <Bell :size="18" />
            <span v-if="notificationsStore.unreadCount > 0" class="notif-badge">
              {{ notificationsStore.unreadCount > 9 ? '9+' : notificationsStore.unreadCount }}
            </span>
          </button>

          <div v-if="notifOpen" class="notif-popover" role="dialog" aria-label="Уведомления">
            <div class="notif-header">
              <span class="notif-title">События в пространствах</span>
              <button
                v-if="notificationsStore.unreadCount > 0"
                type="button"
                class="notif-read-all"
                @click="notificationsStore.markAllRead()"
              >
                <CheckCheck :size="14" />
                <span>Прочитать все</span>
              </button>
            </div>

            <div v-if="notificationsStore.items.length === 0" class="notif-empty">
              Пока нет событий от других участников.
            </div>

            <ul v-else class="notif-list">
              <li v-for="item in notificationsStore.items" :key="item.id">
                <button
                  type="button"
                  class="notif-item"
                  :class="{ 'notif-item--unread': notificationsStore.isUnread(item.id) }"
                  @click="handleNotificationClick(item.id, item.note_id)"
                >
                  <div class="notif-item-top">
                    <span class="notif-space">{{ item.space_name }}</span>
                    <span class="notif-time">{{ formatRecordedAt(item.created_at) }}</span>
                  </div>
                  <div class="notif-item-body">
                    <strong>{{ item.user_label }}</strong> {{ actionLabel(item.action) }}
                    «{{ item.note_title }}»
                  </div>
                  <div v-if="item.details" class="notif-item-details">{{ item.details }}</div>
                </button>
              </li>
            </ul>
          </div>
        </div>

        <button
          type="button"
          class="icon-btn desktop-only-btn"
          :title="theme === 'dark' ? 'Светлая тема' : 'Тёмная тема (ночной режим)'"
          @click="emit('toggleTheme')"
        >
          <Sun v-if="theme === 'dark'" :size="17" />
          <Moon v-else :size="17" />
        </button>

        <RouterLink v-if="route.path === '/welcome'" to="/login" class="header-login-link">
          Войти
        </RouterLink>

        <button
          v-if="showLogout"
          type="button"
          class="icon-btn desktop-only-btn"
          :title="userEmail ? `Выйти (${userEmail})` : 'Выйти из аккаунта'"
          aria-label="Выйти из аккаунта"
          @click="emit('logout')"
        >
          <LogOut :size="16" />
        </button>
      </div>
    </div>
  </header>
</template>

<style scoped>
.app-header {
  position: sticky;
  top: 0;
  z-index: 30;
  padding-top: var(--safe-top);
  background: color-mix(in srgb, var(--bg-canvas) 88%, transparent);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border-bottom: 1px solid var(--border-subtle);
  transition: transform 0.22s ease, opacity 0.2s ease;
  will-change: transform, opacity;
}

.app-header--hidden {
  transform: translateY(-100%);
  opacity: 0;
  pointer-events: none;
}

.header-inner {
  max-width: 1200px;
  margin: 0 auto;
  padding: 10px 16px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.brand {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
  text-decoration: none;
  color: var(--text-primary);
  font-weight: 700;
  font-size: 1.05rem;
  letter-spacing: -0.02em;
  white-space: nowrap;
}

.brand-title {
  white-space: nowrap;
}

@media (max-width: 480px) {
  .header-inner {
    padding: 8px 12px;
    gap: 8px;
  }

  .brand {
    font-size: 0.94rem;
    gap: 6px;
  }
}

.desktop-nav {
  display: none;
  align-items: center;
  gap: 4px;
  padding: 4px;
  border-radius: var(--radius-full);
  background: var(--bg-surface-muted);
}

.nav-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 14px;
  border-radius: var(--radius-full);
  text-decoration: none;
  color: var(--text-secondary);
  font-size: 0.875rem;
  font-weight: 500;
  white-space: nowrap;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.nav-pill-btn {
  border: none;
  background: transparent;
  cursor: pointer;
}

.nav-pill--active {
  background: var(--bg-surface);
  color: var(--text-primary);
  box-shadow: var(--shadow-sm);
}

.nav-count {
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  border-radius: var(--radius-full);
  background: var(--accent-primary);
  color: var(--text-on-accent);
  font-size: 0.7rem;
  font-weight: 700;
  display: inline-grid;
  place-items: center;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.icon-btn {
  width: 34px;
  height: 34px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  display: grid;
  place-items: center;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.icon-btn:hover:not(:disabled) {
  background: var(--bg-surface-hover);
  color: var(--text-primary);
}

.icon-btn:disabled {
  opacity: 0.65;
  cursor: wait;
}

.notif-wrap {
  position: relative;
}

.notif-btn {
  position: relative;
}

.notif-badge {
  position: absolute;
  top: -4px;
  right: -4px;
  min-width: 17px;
  height: 17px;
  padding: 0 4px;
  border-radius: var(--radius-full);
  background: var(--accent-record);
  color: #fff;
  font-size: 0.65rem;
  font-weight: 700;
  display: grid;
  place-items: center;
}

.notif-popover {
  position: absolute;
  top: calc(100% + 8px);
  right: 0;
  z-index: 50;
  width: min(340px, calc(100vw - 24px));
  max-height: 420px;
  overflow-y: auto;
  border-radius: var(--radius-lg);
  border: 1px solid var(--border-strong);
  background: var(--bg-surface);
  box-shadow: var(--shadow-md);
  display: flex;
  flex-direction: column;
}

.notif-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 12px 14px;
  border-bottom: 1px solid var(--border-subtle);
}

.notif-title {
  font-size: 0.85rem;
  font-weight: 700;
}

.notif-read-all {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  border: none;
  background: transparent;
  color: var(--accent-primary-text);
  font-size: 0.78rem;
  font-weight: 600;
}

.notif-empty {
  padding: 20px 14px;
  text-align: center;
  font-size: 0.85rem;
  color: var(--text-muted);
}

.notif-list {
  list-style: none;
  margin: 0;
  padding: 6px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.notif-item {
  width: 100%;
  text-align: left;
  padding: 9px 10px;
  border: none;
  border-radius: var(--radius-md);
  background: transparent;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.notif-item:hover {
  background: var(--bg-surface-hover);
}

.notif-item--unread {
  background: var(--accent-primary-soft);
}

.notif-item-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 0.72rem;
}

.notif-space {
  font-weight: 600;
  color: var(--accent-primary-text);
}

.notif-time {
  color: var(--text-muted);
}

.notif-item-body {
  font-size: 0.83rem;
  color: var(--text-primary);
  line-height: 1.35;
}

.notif-item-details {
  font-size: 0.76rem;
  color: var(--text-secondary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.desktop-only-btn {
  display: none;
}

.header-login-link {
  padding: 6px 14px;
  border-radius: var(--radius-full);
  background: var(--accent-primary);
  color: var(--text-on-accent);
  text-decoration: none;
  font-size: 0.84rem;
  font-weight: 600;
}

@media (min-width: 820px) {
  .header-inner {
    padding: 12px 24px;
  }

  .desktop-nav {
    display: flex;
  }

  .desktop-only-btn {
    display: grid;
  }
}
</style>
