import { isNativeCapacitorPlatform } from '@/services/storage/NativeStorageAdapter'
import type { SpaceNotification } from '@/types/note'

const ENABLED_KEY = 'popolochkam_native_notifications_enabled_v1'
export const APK_UPDATE_ACTION_TYPE_ID = 'apk-update'
export const APK_UPDATE_ACTION_ID = 'update-apk'

export type SystemNotificationPermission = 'granted' | 'denied' | 'prompt' | 'unsupported'

export interface SystemNotificationAction {
  action: string
  title: string
}

export interface SystemNotificationPayload {
  id: string
  title: string
  body: string
  route?: string
  tag?: string
  actionTypeId?: string
  actions?: SystemNotificationAction[]
  extra?: Record<string, unknown>
}

export interface NotificationClickInfo {
  route: string
  actionId?: string
  extra?: Record<string, unknown>
}

export interface CapacitorLocalNotificationsPlugin {
  checkPermissions(): Promise<{ display: string }>
  requestPermissions(): Promise<{ display: string }>
  registerActionTypes?(options: {
    types: Array<{
      id: string
      actions: Array<{ id: string; title: string }>
    }>
  }): Promise<void>
  schedule(options: {
    notifications: Array<{
      id: number
      title: string
      body: string
      smallIcon?: string
      iconColor?: string
      schedule?: { at: Date }
      actionTypeId?: string
      extra?: Record<string, unknown>
    }>
  }): Promise<unknown>
  addListener?(
    eventName: 'localNotificationActionPerformed',
    listenerFunc: (event: {
      actionId?: string
      notification?: { extra?: Record<string, unknown> }
    }) => void
  ): Promise<{ remove: () => Promise<void> }>
}

interface CapacitorWindow extends Window {
  Capacitor?: {
    isNativePlatform?: () => boolean
    Plugins?: Record<string, unknown>
  }
}

let clickListenerRegistered = false
let actionTypesRegistered = false
let clickHandler: ((info: NotificationClickInfo) => void) | null = null

export function registerNotificationClickHandler(
  handler: (info: NotificationClickInfo) => void
): void {
  clickHandler = handler
  void ensureCapacitorClickListener()
}

export function hashStringToPositiveInt32(value: string): number {
  let hash = 2166136261
  for (let i = 0; i < value.length; i += 1) {
    hash ^= value.charCodeAt(i)
    hash = Math.imul(hash, 16777619)
  }
  const positive = hash & 0x7fffffff
  return positive === 0 ? 1 : positive
}

async function resolveLocalNotificationsPlugin(): Promise<{
  plugin: CapacitorLocalNotificationsPlugin | null
}> {
  if (!isNativeCapacitorPlatform()) return { plugin: null }

  if (typeof window !== 'undefined') {
    const winPlugin = (window as CapacitorWindow).Capacitor?.Plugins?.LocalNotifications as
      | CapacitorLocalNotificationsPlugin
      | undefined
    if (winPlugin) return { plugin: winPlugin }
  }

  try {
    const mod = (await import(/* @vite-ignore */ '@capacitor/local-notifications')) as {
      LocalNotifications?: CapacitorLocalNotificationsPlugin
    }
    if (mod?.LocalNotifications) return { plugin: mod.LocalNotifications }
  } catch {
    // ignore missing module in web-only builds
  }

  return { plugin: null }
}

async function ensureCapacitorActionTypes(
  plugin: CapacitorLocalNotificationsPlugin
): Promise<void> {
  if (actionTypesRegistered || typeof plugin.registerActionTypes !== 'function') return
  actionTypesRegistered = true
  try {
    await plugin.registerActionTypes({
      types: [
        {
          id: APK_UPDATE_ACTION_TYPE_ID,
          actions: [{ id: APK_UPDATE_ACTION_ID, title: 'Обновить' }]
        }
      ]
    })
  } catch {
    actionTypesRegistered = false
  }
}

async function ensureCapacitorClickListener(): Promise<void> {
  if (clickListenerRegistered) return
  const { plugin } = await resolveLocalNotificationsPlugin()
  if (!plugin || typeof plugin.addListener !== 'function') return

  clickListenerRegistered = true
  try {
    await plugin.addListener('localNotificationActionPerformed', (event) => {
      const extra = event?.notification?.extra
      const route = typeof extra?.route === 'string' && extra.route ? extra.route : '/notifications'
      if (clickHandler) {
        clickHandler({
          route,
          actionId: event?.actionId,
          extra
        })
      }
    })
  } catch {
    clickListenerRegistered = false
  }
}

export function isSystemNotificationsSupported(): boolean {
  if (isNativeCapacitorPlatform()) return true
  return typeof window !== 'undefined' && 'Notification' in window
}

export function isSystemNotificationsEnabled(): boolean {
  try {
    const raw = localStorage.getItem(ENABLED_KEY)
    if (raw === null) return true
    return raw === 'true'
  } catch {
    return true
  }
}

export function setSystemNotificationsEnabled(enabled: boolean): void {
  try {
    localStorage.setItem(ENABLED_KEY, enabled ? 'true' : 'false')
  } catch {
    // ignore storage errors
  }
}

function mapCapacitorPermission(display: string | undefined): SystemNotificationPermission {
  if (display === 'granted') return 'granted'
  if (display === 'denied') return 'denied'
  return 'prompt'
}

export async function getSystemNotificationPermission(): Promise<SystemNotificationPermission> {
  if (isNativeCapacitorPlatform()) {
    const { plugin } = await resolveLocalNotificationsPlugin()
    if (!plugin) return 'unsupported'
    try {
      const res = await plugin.checkPermissions()
      return mapCapacitorPermission(res?.display)
    } catch {
      return 'unsupported'
    }
  }

  if (typeof window === 'undefined' || !('Notification' in window)) {
    return 'unsupported'
  }
  const perm = window.Notification.permission
  if (perm === 'granted') return 'granted'
  if (perm === 'denied') return 'denied'
  return 'prompt'
}

export async function requestSystemNotificationPermission(): Promise<SystemNotificationPermission> {
  if (isNativeCapacitorPlatform()) {
    const { plugin } = await resolveLocalNotificationsPlugin()
    if (!plugin) return 'unsupported'
    try {
      const res = await plugin.requestPermissions()
      const mapped = mapCapacitorPermission(res?.display)
      if (mapped === 'granted') {
        void ensureCapacitorClickListener()
      }
      return mapped
    } catch {
      return 'denied'
    }
  }

  if (typeof window === 'undefined' || !('Notification' in window)) {
    return 'unsupported'
  }
  try {
    const res = await window.Notification.requestPermission()
    if (res === 'granted') return 'granted'
    if (res === 'denied') return 'denied'
    return 'prompt'
  } catch {
    return 'denied'
  }
}

export function formatSpaceNotificationText(item: SpaceNotification): {
  title: string
  body: string
} {
  const title = item.space_name
    ? `${item.space_name} · ${item.note_title || 'Заметка'}`
    : item.note_title || 'Новое событие'
  const detail = item.details?.trim() || item.action
  const body = item.user_label ? `${item.user_label}: ${detail}` : detail
  return { title, body }
}

export async function dispatchSystemNotification(
  payload: SystemNotificationPayload
): Promise<boolean> {
  if (!isSystemNotificationsEnabled()) return false

  const permission = await getSystemNotificationPermission()
  if (permission !== 'granted') return false

  const route = payload.route ?? '/notifications'

  if (isNativeCapacitorPlatform()) {
    const { plugin } = await resolveLocalNotificationsPlugin()
    if (!plugin) return false
    try {
      await ensureCapacitorActionTypes(plugin)
      await ensureCapacitorClickListener()
      await plugin.schedule({
        notifications: [
          {
            id: hashStringToPositiveInt32(payload.id),
            title: payload.title,
            body: payload.body,
            smallIcon: 'ic_stat_popolochkam',
            iconColor: '#0284C7',
            schedule: { at: new Date(Date.now() + 150) },
            ...(payload.actionTypeId ? { actionTypeId: payload.actionTypeId } : {}),
            extra: { route, ...(payload.extra ?? {}) }
          }
        ]
      })
      return true
    } catch {
      return false
    }
  }

  if (typeof window === 'undefined' || !('Notification' in window)) {
    return false
  }

  try {
    if (typeof navigator !== 'undefined' && 'serviceWorker' in navigator) {
      const registration = await Promise.race([
        navigator.serviceWorker.ready,
        new Promise<null>((resolve) => setTimeout(() => resolve(null), 500))
      ])
      if (registration && typeof registration.showNotification === 'function') {
        await registration.showNotification(payload.title, {
          body: payload.body,
          icon: '/pwa-192x192.png',
          badge: '/pwa-192x192.png',
          tag: payload.tag ?? payload.id,
          ...(payload.actions ? { actions: payload.actions } : {}),
          data: { route, ...(payload.extra ?? {}) }
        } as NotificationOptions)
        return true
      }
    }

    const notif = new window.Notification(payload.title, {
      body: payload.body,
      icon: '/pwa-192x192.png',
      tag: payload.tag ?? payload.id
    })
    notif.onclick = () => {
      try {
        window.focus()
      } catch {
        // ignore focus error
      }
      if (clickHandler) {
        clickHandler({
          route,
          extra: payload.extra
        })
      }
      notif.close()
    }
    return true
  } catch {
    return false
  }
}
