<script setup lang="ts">
import { onMounted, onUnmounted } from 'vue'
import { RouterView, useRoute, useRouter } from 'vue-router'
import { Download, RefreshCw, X } from 'lucide-vue-next'
import ToastContainer from '@/components/common/ToastContainer.vue'
import AppHeader from '@/components/layout/AppHeader.vue'
import MobileNav from '@/components/layout/MobileNav.vue'
import SettingsDrawer from '@/components/layout/SettingsDrawer.vue'
import { useSettingsDrawer } from '@/composables/useSettingsDrawer'
import { useApkUpdate } from '@/composables/useApkUpdate'
import { usePwaUpdate } from '@/composables/usePwaUpdate'
import { useTheme } from '@/composables/useTheme'
import { useToast } from '@/composables/useToast'
import {
  APK_UPDATE_ACTION_ID,
  registerNotificationClickHandler
} from '@/services/notifications/LocalNotificationService'
import { useAuthStore } from '@/stores/authStore'
import { useNotesStore } from '@/stores/notesStore'
import { useNotificationsStore } from '@/stores/notificationsStore'
import { useSpacesStore } from '@/stores/spacesStore'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()
const store = useNotesStore()
const spacesStore = useSpacesStore()
const notificationsStore = useNotificationsStore()
const toast = useToast()
const { theme, toggleTheme } = useTheme()
const { needRefresh, isUpdating, checkForUpdate, applyUpdateAndClearCache } = usePwaUpdate()
const {
  hasApkUpdate,
  apkUpdateDismissed,
  latestApkVersion,
  checkForApkUpdate,
  startApkUpdate,
  dismissApkBanner
} = useApkUpdate()

function handleVisibilityChange() {
  if (document.visibilityState === 'visible') {
    void checkForApkUpdate()
  }
}

function handleWidgetRouteEvent(event: Event) {
  const customEvent = event as CustomEvent<{ route?: string }>
  const targetRoute = customEvent.detail?.route
  if (typeof targetRoute === 'string' && targetRoute.startsWith('/')) {
    void router.push(targetRoute)
  }
}

onMounted(async () => {
  registerNotificationClickHandler((info) => {
    if (info.actionId === APK_UPDATE_ACTION_ID || info.extra?.action === APK_UPDATE_ACTION_ID) {
      const overrideUrl = typeof info.extra?.apkUrl === 'string' ? info.extra.apkUrl : undefined
      startApkUpdate(overrideUrl)
      return
    }
    void router.push(info.route)
  })
  if (typeof document !== 'undefined') {
    document.addEventListener('visibilitychange', handleVisibilityChange)
  }
  if (typeof window !== 'undefined') {
    window.addEventListener('popolochkam:widget-route', handleWidgetRouteEvent)
    const bridge = (window as Window & {
      PopolochkamWidget?: { consumeInitialRoute?: () => string }
    }).PopolochkamWidget
    const initialWidgetRoute = bridge?.consumeInitialRoute?.()
    if (typeof initialWidgetRoute === 'string' && initialWidgetRoute.startsWith('/')) {
      void router.replace(initialWidgetRoute)
    }
  }
  await authStore.init()
  await Promise.all([
    store.init(),
    spacesStore.loadSpaces(),
    notificationsStore.loadNotifications(),
    checkForApkUpdate()
  ])
  if (authStore.isAuthenticated) {
    notificationsStore.startPolling()
  }
})

onUnmounted(() => {
  if (typeof document !== 'undefined') {
    document.removeEventListener('visibilitychange', handleVisibilityChange)
  }
  if (typeof window !== 'undefined') {
    window.removeEventListener('popolochkam:widget-route', handleWidgetRouteEvent)
  }
})

async function handleSyncOnly() {
  await Promise.all([
    store.triggerSyncNow(),
    spacesStore.loadSpaces(true),
    notificationsStore.loadNotifications()
  ])
  if (store.lastSyncError) {
    toast.error(`Ошибка синхронизации: ${store.lastSyncError}`)
  } else {
    toast.success('Заметки синхронизированы')
  }
  void checkForUpdate()
  void checkForApkUpdate()
}

const { isOpen: isSettingsOpen, open: openSettingsDrawer, close: closeSettingsDrawer } = useSettingsDrawer()
const TAB_ROUTES = ['/', '/tasks', '/ideas', '/assistant'] as const

let swipeStartX = 0
let swipeStartY = 0
let swipeStartTime = 0
let swipeIgnore = false

function onAppTouchStart(e: TouchEvent) {
  const touch = e.touches[0]
  if (!touch || typeof window === 'undefined') return
  const x = touch.clientX
  if (x < 28 || x > window.innerWidth - 28) {
    swipeIgnore = true
    return
  }
  const target = e.target as HTMLElement | null
  if (
    target?.closest(
      'input, textarea, select, .controls-bar, .space-tabs, .tags-strip, .quick-chips, .tag-picker, .destination-chips'
    )
  ) {
    swipeIgnore = true
    return
  }
  let el: HTMLElement | null = target
  while (el && el !== e.currentTarget) {
    const style = window.getComputedStyle(el)
    if (
      (style.overflowX === 'auto' || style.overflowX === 'scroll') &&
      el.scrollWidth > el.clientWidth + 4
    ) {
      swipeIgnore = true
      return
    }
    el = el.parentElement
  }
  swipeIgnore = false
  swipeStartX = x
  swipeStartY = touch.clientY
  swipeStartTime = Date.now()
}

function onAppTouchEnd(e: TouchEvent) {
  if (swipeIgnore || !swipeStartTime) return
  const touch = e.changedTouches[0]
  if (!touch) return
  const dt = Date.now() - swipeStartTime
  swipeStartTime = 0
  if (dt > 550) return
  const dx = touch.clientX - swipeStartX
  const dy = touch.clientY - swipeStartY
  if (Math.abs(dx) < 64 || Math.abs(dx) < Math.abs(dy) * 1.5) return

  if (isSettingsOpen.value) {
    if (dx > 0) closeSettingsDrawer()
    return
  }
  const idx = TAB_ROUTES.indexOf(route.path as (typeof TAB_ROUTES)[number])
  if (idx === -1) return
  if (dx < 0) {
    if (idx < TAB_ROUTES.length - 1) {
      void router.push(TAB_ROUTES[idx + 1])
    } else {
      openSettingsDrawer()
    }
  } else if (idx > 0) {
    void router.push(TAB_ROUTES[idx - 1])
  }
}

async function handleLogout() {
  await authStore.signOut()
  await store.onAuthSignedOut()
  spacesStore.reset()
  notificationsStore.reset()
  await router.replace('/login')
}
</script>

<template>
  <div
    class="app-shell"
    :class="{
      'app-shell--chat-lock':
        route.path === '/settings/faq' ||
        route.path === '/welcome' ||
        route.path === '/assistant' ||
        route.path === '/brain',
      'app-shell--brain-immersive': route.path === '/brain',
      'app-shell--no-nav': route.path === '/welcome' || route.path === '/login'
    }"
  >
    <AppHeader
      class="app-shell-header"
      :health="store.syncHealth"
      :pending-count="store.pendingCount"
      :pending-notes="store.pendingNotes"
      :last-sync-error="store.lastSyncError"
      :theme="theme"
      :show-logout="authStore.isAuthEnabled && authStore.isAuthenticated"
      :user-email="authStore.userEmail"
      @toggle-theme="toggleTheme"
      @sync-now="handleSyncOnly"
      @logout="handleLogout"
    />

    <div v-if="needRefresh" class="pwa-update-banner" role="status">
      <span class="pwa-update-text">Доступна новая версия приложения</span>
      <button
        type="button"
        class="pwa-update-btn"
        :disabled="isUpdating"
        @click="applyUpdateAndClearCache"
      >
        <RefreshCw :size="14" :class="{ 'spin-icon': isUpdating }" />
        <span>{{ isUpdating ? 'Обновление…' : 'Обновить' }}</span>
      </button>
    </div>

    <div v-else-if="hasApkUpdate && !apkUpdateDismissed" class="pwa-update-banner" role="status">
      <span class="pwa-update-text">
        Доступно обновление APK (v{{ latestApkVersion }})
      </span>
      <button type="button" class="pwa-update-btn" @click="startApkUpdate()">
        <Download :size="14" />
        <span>Обновить</span>
      </button>
      <button
        type="button"
        class="pwa-dismiss-btn"
        aria-label="Скрыть уведомление об обновлении"
        @click="dismissApkBanner"
      >
        <X :size="14" />
      </button>
    </div>

    <div
      class="app-content"
      @touchstart.passive="onAppTouchStart"
      @touchend.passive="onAppTouchEnd"
    >
      <RouterView />
    </div>

    <ToastContainer />

    <MobileNav
      v-if="route.path !== '/login' && route.path !== '/welcome' && authStore.isAuthenticated"
      :pending-count="store.pendingCount"
    />

    <SettingsDrawer />
  </div>
</template>

<style scoped>
.app-shell {
  min-height: 100dvh;
  display: flex;
  flex-direction: column;
}

.app-shell--chat-lock {
  height: 100dvh;
  overflow: hidden;
}

.pwa-update-banner {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  padding: 8px 16px;
  background: var(--accent-primary-soft);
  border-bottom: 1px solid color-mix(in srgb, var(--accent-primary) 30%, transparent);
  font-size: 0.85rem;
}

.pwa-update-text {
  color: var(--text-primary);
  font-weight: 500;
}

.pwa-update-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 12px;
  border: none;
  border-radius: var(--radius-full);
  background: var(--accent-primary);
  color: var(--text-on-accent);
  font-size: 0.8rem;
  font-weight: 600;
}

.pwa-update-btn:disabled {
  opacity: 0.65;
  cursor: wait;
}

.pwa-dismiss-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 4px;
  border: none;
  border-radius: var(--radius-full);
  background: transparent;
  color: var(--text-secondary);
}

.app-content {
  flex: 1;
  padding-bottom: calc(var(--nav-height) + var(--safe-bottom));
}

.app-shell--no-nav .app-content {
  padding-bottom: 0;
}

.app-shell--chat-lock .app-content {
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
}

@media (max-width: 819px) {
  .app-shell--brain-immersive .app-shell-header {
    display: none;
  }
}

@media (min-width: 820px) {
  .app-content {
    padding-bottom: 16px;
  }

  .app-shell--chat-lock .app-content {
    padding-bottom: 0;
  }
}
</style>
