<script setup lang="ts">
import { computed, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Brain, ChevronRight, Gauge, HelpCircle, Link2, Smartphone, Sparkles, User, Users, X } from 'lucide-vue-next'
import { useSettingsDrawer } from '@/composables/useSettingsDrawer'
import { useAuthStore } from '@/stores/authStore'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()
const { isOpen, close } = useSettingsDrawer()

const items = computed(() => [
  {
    section: 'brain',
    to: '/brain',
    label: 'Second Brain',
    description: 'Личный AI-чат, категории, память и озвучка',
    icon: Brain,
    visible: authStore.isSuperadmin
  },
  {
    section: 'brain-limits',
    to: '/brain/limits',
    label: 'Лимиты моделей ИИ',
    description: 'Использование RPM, TPM и RPD за сутки',
    icon: Gauge,
    visible: authStore.isSuperadmin
  },
  {
    section: 'profile',
    to: '/settings/profile',
    label: 'Профиль пользователя',
    description: 'Аккаунт, синхронизация и тема',
    icon: User,
    visible: true
  },
  {
    section: 'spaces',
    to: '/settings/spaces',
    label: 'Общие пространства',
    description: 'Совместные списки и ссылки-приглашения',
    icon: Users,
    visible: !authStore.isAuthEnabled || authStore.isAuthenticated
  },
  {
    section: 'ai',
    to: '/settings/ai',
    label: 'Мои инструкции для AI',
    description: 'Личные правила и память о вас',
    icon: Sparkles,
    visible: true
  },
  {
    section: 'channels',
    to: '/settings/channels',
    label: 'Каналы и экспорт',
    description: 'Telegram, Apple Shortcuts и выгрузка базы',
    icon: Link2,
    visible: true
  },
  {
    section: 'app',
    to: '/settings/app',
    label: 'Приложение и уведомления',
    description: 'Android APK и системные уведомления',
    icon: Smartphone,
    visible: true
  },
  {
    section: 'faq',
    to: '/settings/faq',
    label: 'Помощь и FAQ',
    description: 'Чат-помощник по возможностям приложения',
    icon: HelpCircle,
    visible: true
  }
])

const visibleItems = computed(() => items.value.filter((item) => item.visible))

function isActive(to: string): boolean {
  return route.path === to
}

function navigateTo(to: string) {
  close()
  void router.push(to)
}

function handleKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape' && isOpen.value) {
    close()
  }
}

onMounted(() => {
  window.addEventListener('keydown', handleKeydown)
})

onUnmounted(() => {
  window.removeEventListener('keydown', handleKeydown)
})
</script>

<template>
  <Teleport to="body">
    <Transition name="drawer-fade">
      <div v-if="isOpen" class="settings-backdrop" @click="close">
        <aside
          class="settings-drawer"
          role="dialog"
          aria-modal="true"
          aria-label="Разделы настроек"
          @click.stop
        >
          <header class="drawer-header">
            <div>
              <h2 class="drawer-title">Настройки</h2>
              <p v-if="authStore.userEmail" class="drawer-subtitle">{{ authStore.userEmail }}</p>
            </div>
            <button
              type="button"
              class="drawer-close"
              aria-label="Закрыть меню настроек"
              @click="close"
            >
              <X :size="18" />
            </button>
          </header>

          <nav class="drawer-nav" aria-label="Подразделы настроек">
            <button
              v-for="item in visibleItems"
              :key="item.section"
              type="button"
              class="drawer-item"
              :class="{ 'drawer-item--active': isActive(item.to) }"
              @click="navigateTo(item.to)"
            >
              <span class="drawer-item-icon">
                <component :is="item.icon" :size="18" />
              </span>
              <span class="drawer-item-body">
                <span class="drawer-item-label">{{ item.label }}</span>
                <span class="drawer-item-desc">{{ item.description }}</span>
              </span>
              <ChevronRight :size="16" class="drawer-item-arrow" />
            </button>
          </nav>
        </aside>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.settings-backdrop {
  position: fixed;
  inset: 0;
  z-index: 60;
  background: rgba(9, 12, 16, 0.48);
  backdrop-filter: blur(4px);
  -webkit-backdrop-filter: blur(4px);
  display: flex;
  justify-content: flex-end;
}

.settings-drawer {
  width: min(360px, 90vw);
  height: 100%;
  background: var(--bg-surface);
  border-left: 1px solid var(--border-subtle);
  box-shadow: var(--shadow-md);
  display: flex;
  flex-direction: column;
  padding: calc(16px + var(--safe-top)) 16px calc(20px + var(--safe-bottom));
  gap: 16px;
}

.drawer-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--border-subtle);
}

.drawer-title {
  margin: 0;
  font-size: 1.15rem;
  font-weight: 700;
}

.drawer-subtitle {
  margin: 3px 0 0;
  font-size: 0.8rem;
  color: var(--text-muted);
  word-break: break-all;
}

.drawer-close {
  width: 34px;
  height: 34px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  color: var(--text-secondary);
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

.drawer-close:hover {
  background: var(--bg-surface-hover);
  color: var(--text-primary);
}

.drawer-nav {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.drawer-item {
  width: 100%;
  text-align: left;
  padding: 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  color: var(--text-primary);
  display: flex;
  align-items: center;
  gap: 12px;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.drawer-item:hover {
  background: var(--bg-surface-hover);
  border-color: var(--border-strong);
}

.drawer-item--active {
  background: var(--accent-primary-soft);
  border-color: color-mix(in srgb, var(--accent-primary) 45%, var(--border-subtle));
}

.drawer-item-icon {
  width: 36px;
  height: 36px;
  border-radius: var(--radius-md);
  background: var(--bg-surface);
  color: var(--accent-primary-text);
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

.drawer-item--active .drawer-item-icon {
  background: var(--accent-primary);
  color: var(--text-on-accent);
}

.drawer-item-body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.drawer-item-label {
  font-size: 0.94rem;
  font-weight: 600;
}

.drawer-item-desc {
  font-size: 0.78rem;
  color: var(--text-secondary);
  line-height: 1.3;
}

.drawer-item-arrow {
  color: var(--text-muted);
  flex-shrink: 0;
}

.drawer-fade-enter-active,
.drawer-fade-leave-active {
  transition: opacity 0.2s ease;
}

.drawer-fade-enter-active .settings-drawer,
.drawer-fade-leave-active .settings-drawer {
  transition: transform 0.22s ease;
}

.drawer-fade-enter-from,
.drawer-fade-leave-to {
  opacity: 0;
}

.drawer-fade-enter-from .settings-drawer,
.drawer-fade-leave-to .settings-drawer {
  transform: translateX(100%);
}
</style>
