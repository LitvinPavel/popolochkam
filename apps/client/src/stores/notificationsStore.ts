import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import {
  dispatchSystemNotification,
  formatSpaceNotificationText
} from '@/services/notifications/LocalNotificationService'
import { ApiSyncTransport } from '@/services/sync/ApiSyncTransport'
import { useAuthStore } from '@/stores/authStore'
import type { SpaceNotification } from '@/types/note'

const READ_IDS_KEY = 'popolochkam_read_notification_ids_v1'
const NOTIFIED_IDS_KEY = 'popolochkam_notified_notification_ids_v1'
const POLL_INTERVAL_MS = 30_000

function loadIdSet(key: string): { ids: Set<string>; initialized: boolean } {
  try {
    const raw = localStorage.getItem(key)
    if (raw === null) return { ids: new Set(), initialized: false }
    const parsed = JSON.parse(raw)
    if (Array.isArray(parsed)) {
      return {
        ids: new Set(parsed.filter((v): v is string => typeof v === 'string')),
        initialized: true
      }
    }
  } catch {
    // ignore storage errors
  }
  return { ids: new Set(), initialized: false }
}

function saveIdSet(key: string, ids: Set<string>): void {
  try {
    localStorage.setItem(key, JSON.stringify([...ids].slice(-200)))
  } catch {
    // ignore storage errors
  }
}

export const useNotificationsStore = defineStore('notifications', () => {
  const authStore = useAuthStore()
  const items = ref<SpaceNotification[]>([])
  const readIds = ref<Set<string>>(loadIdSet(READ_IDS_KEY).ids)
  const initialNotified = loadIdSet(NOTIFIED_IDS_KEY)
  let notifiedIds = initialNotified.ids
  let hasNotifiedBaseline = initialNotified.initialized
  const loading = ref(false)
  let pollTimer: ReturnType<typeof setInterval> | null = null

  const configuredBaseUrl = (
    import.meta.env.VITE_API_BASE_URL || (import.meta.env.PROD ? '/api' : '')
  ).trim()

  const apiTransport = configuredBaseUrl
    ? new ApiSyncTransport({
        baseUrl: configuredBaseUrl,
        token: import.meta.env.VITE_API_TOKEN ?? '',
        getToken: (forceRefresh) => authStore.getValidAccessToken(forceRefresh)
      })
    : null

  const unreadCount = computed(
    () => items.value.filter((n) => !readIds.value.has(n.id)).length
  )

  function isUnread(id: string): boolean {
    return !readIds.value.has(id)
  }

  async function notifyNewItems(list: SpaceNotification[]): Promise<void> {
    if (!hasNotifiedBaseline) {
      for (const item of list) {
        notifiedIds.add(item.id)
      }
      hasNotifiedBaseline = true
      saveIdSet(NOTIFIED_IDS_KEY, notifiedIds)
      return
    }

    const freshUnread = list.filter(
      (item) => !readIds.value.has(item.id) && !notifiedIds.has(item.id)
    )
    if (freshUnread.length === 0) return

    for (const item of freshUnread) {
      notifiedIds.add(item.id)
    }
    saveIdSet(NOTIFIED_IDS_KEY, notifiedIds)

    for (const item of freshUnread.slice(0, 3)) {
      const { title, body } = formatSpaceNotificationText(item)
      await dispatchSystemNotification({
        id: item.id,
        title,
        body,
        route: '/notifications',
        tag: `space-notif-${item.id}`
      })
    }
  }

  async function loadNotifications(): Promise<void> {
    if (!apiTransport || !authStore.isAuthenticated) return
    loading.value = true
    try {
      const fetched = await apiTransport.listSpaceNotifications(30)
      items.value = fetched
      await notifyNewItems(fetched)
    } catch {
      // ignore temporary network errors
    } finally {
      loading.value = false
    }
  }

  function markRead(id: string): void {
    if (readIds.value.has(id)) return
    const next = new Set(readIds.value)
    next.add(id)
    readIds.value = next
    saveIdSet(READ_IDS_KEY, next)
  }

  function markAllRead(): void {
    const next = new Set(readIds.value)
    for (const item of items.value) {
      next.add(item.id)
    }
    readIds.value = next
    saveIdSet(READ_IDS_KEY, next)
  }

  function startPolling(): void {
    if (!apiTransport || pollTimer !== null) return
    pollTimer = setInterval(() => {
      if (typeof document === 'undefined' || document.visibilityState === 'visible') {
        void loadNotifications()
      }
    }, POLL_INTERVAL_MS)
  }

  function stopPolling(): void {
    if (pollTimer !== null) {
      clearInterval(pollTimer)
      pollTimer = null
    }
  }

  function reset(): void {
    stopPolling()
    items.value = []
  }

  return {
    items,
    loading,
    unreadCount,
    isUnread,
    loadNotifications,
    markRead,
    markAllRead,
    startPolling,
    stopPolling,
    reset
  }
})
