<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { Inbox, LogOut, Mic, Moon, RefreshCw, Sparkles, Sun, User } from 'lucide-vue-next'
import AppLogo from '@/components/common/AppLogo.vue'
import SyncBadge from '@/components/common/SyncBadge.vue'
import type { SyncHealth } from '@/types/note'
import type { ThemeMode } from '@/composables/useTheme'

interface Props {
  health: SyncHealth
  pendingCount: number
  lastSyncError?: string | null
  openQuestionsCount: number
  theme: ThemeMode
  showLogout?: boolean
  userEmail?: string
}

interface Emits {
  toggleTheme: []
  syncNow: []
  logout: []
}

const props = defineProps<Props>()
const emit = defineEmits<Emits>()

const route = useRoute()

const navItems = computed(() => [
  { to: '/', label: 'Запись', icon: Mic, badge: 0 },
  { to: '/inbox', label: 'Полочки', icon: Inbox, badge: props.pendingCount },
  { to: '/questions', label: 'Вопросы AI', icon: Sparkles, badge: props.openQuestionsCount },
  { to: '/profile', label: 'Профиль', icon: User, badge: 0 }
])

const isSyncing = computed(() => props.health === 'syncing')
</script>

<template>
  <header class="app-header">
    <div class="header-inner">
      <RouterLink to="/" class="brand">
        <AppLogo :size="32" />
        <span class="brand-title">По полочкам</span>
      </RouterLink>

      <nav v-if="route.path !== '/login'" class="desktop-nav" aria-label="Основная навигация">
        <RouterLink
          v-for="item in navItems"
          :key="item.to"
          :to="item.to"
          class="nav-pill"
          :class="{ 'nav-pill--active': route.path === item.to }"
        >
          <component :is="item.icon" :size="16" />
          <span>{{ item.label }}</span>
          <span v-if="item.badge > 0" class="nav-count">{{ item.badge }}</span>
        </RouterLink>
      </nav>

      <div class="header-actions">
        <template v-if="route.path !== '/login'">
          <SyncBadge
            :health="health"
            :pending-count="pendingCount"
            :last-error="lastSyncError"
            @sync-click="emit('syncNow')"
          />

          <button
            type="button"
            class="icon-btn"
            :disabled="isSyncing"
            title="Обновить и синхронизировать заметки"
            aria-label="Обновить и синхронизировать заметки"
            @click="emit('syncNow')"
          >
            <RefreshCw :size="17" :class="{ 'spin-icon': isSyncing }" />
          </button>
        </template>

        <button
          type="button"
          class="icon-btn desktop-only-btn"
          :title="theme === 'dark' ? 'Светлая тема' : 'Тёмная тема (ночной режим)'"
          @click="emit('toggleTheme')"
        >
          <Sun v-if="theme === 'dark'" :size="17" />
          <Moon v-else :size="17" />
        </button>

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
  transition: background-color 0.15s ease, color 0.15s ease;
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

.desktop-only-btn {
  display: none;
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
