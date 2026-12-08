import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { ApiSyncTransport } from '@/services/sync/ApiSyncTransport'
import { useAuthStore } from '@/stores/authStore'
import type { SpaceNotification } from '@/types/note'

const READ_IDS_KEY = 'popolochkam_read_notification_ids_v1'
const POLL_INTERVAL_MS = 30_000

function loadReadIds(): Set<string> {
  try {
    const raw = localStorage.getItem(READ_IDS_KEY)
    if (!raw) return new Set()
    const parsed = JSON.parse(raw)
    if (Array.isArray(parsed)) {
      return new Set(parsed.filter((v): v is string => typeof v === 'string'))
    }
  } catch {
    // ignore storage errors
  }
  return new Set()
}

function saveReadIds(ids: Set<string>): void {
  try {
    localStorage.setItem(READ_IDS_KEY, JSON.stringify([...ids].slice(-200)))
  } catch {
    // ignore storage errors
  }
}

export const useNotificationsStore = defineStore('notifications', () => {
  const authStore = useAuthStore()
  const items = ref<SpaceNotification[]>([])
  const readIds = ref<Set<string>>(loadReadIds())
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

  async function loadNotifications(): Promise<void> {
    if (!apiTransport || !authStore.isAuthenticated) return
    loading.value = true
    try {
      items.value = await apiTransport.listSpaceNotifications(30)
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
    saveReadIds(next)
  }

  function markAllRead(): void {
    const next = new Set(readIds.value)
    for (const item of items.value) {
      next.add(item.id)
    }
    readIds.value = next
    saveReadIds(next)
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
