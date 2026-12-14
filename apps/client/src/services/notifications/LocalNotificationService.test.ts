import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  dispatchSystemNotification,
  formatSpaceNotificationText,
  getSystemNotificationPermission,
  hashStringToPositiveInt32,
  isSystemNotificationsEnabled,
  requestSystemNotificationPermission,
  setSystemNotificationsEnabled
} from './LocalNotificationService'

function createMemoryStorage(): Storage {
  const store = new Map<string, string>()
  return {
    get length() {
      return store.size
    },
    clear() {
      store.clear()
    },
    getItem(key: string) {
      return store.get(key) ?? null
    },
    key(index: number) {
      return [...store.keys()][index] ?? null
    },
    removeItem(key: string) {
      store.delete(key)
    },
    setItem(key: string, value: string) {
      store.set(key, String(value))
    }
  }
}

describe('LocalNotificationService', () => {
  const originalNotification = globalThis.Notification
  const originalLocalStorage = globalThis.localStorage
  const originalWindow = (globalThis as Record<string, unknown>).window

  beforeEach(() => {
    const storage = createMemoryStorage()
    vi.stubGlobal('localStorage', storage)
    if (typeof originalWindow === 'undefined') {
      vi.stubGlobal('window', globalThis)
    }
    vi.restoreAllMocks()
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    if (originalNotification) {
      globalThis.Notification = originalNotification
    } else {
      delete (globalThis as Record<string, unknown>).Notification
    }
    if (originalLocalStorage) {
      globalThis.localStorage = originalLocalStorage
    }
    delete (globalThis as Record<string, unknown>).Capacitor
  })

  it('persists notification enabled preference', () => {
    expect(isSystemNotificationsEnabled()).toBe(true)
    setSystemNotificationsEnabled(false)
    expect(isSystemNotificationsEnabled()).toBe(false)
    setSystemNotificationsEnabled(true)
    expect(isSystemNotificationsEnabled()).toBe(true)
  })

  it('generates positive 32-bit integer ids deterministically', () => {
    const id1 = hashStringToPositiveInt32('notif-abc-123')
    const id2 = hashStringToPositiveInt32('notif-abc-123')
    expect(id1).toBe(id2)
    expect(id1).toBeGreaterThan(0)
    expect(id1).toBeLessThanOrEqual(0x7fffffff)
  })

  it('formats space notification title and body', () => {
    const formatted = formatSpaceNotificationText({
      id: '1',
      note_id: 'n1',
      note_title: 'Купить молоко',
      space_id: 's1',
      space_name: 'Семья',
      user_label: 'Анна',
      action: 'added_item',
      details: 'Добавила пункт в список',
      created_at: '2026-12-14T10:00:00Z'
    })
    expect(formatted.title).toBe('Семья · Купить молоко')
    expect(formatted.body).toBe('Анна: Добавила пункт в список')
  })

  it('dispatches Web Notification when granted and enabled', async () => {
    const closeSpy = vi.fn()
    const ctorSpy = vi.fn().mockImplementation(() => ({
      close: closeSpy,
      onclick: null
    }))
    ;(ctorSpy as unknown as { permission: string }).permission = 'granted'
    ;(ctorSpy as unknown as { requestPermission: () => Promise<string> }).requestPermission =
      vi.fn().mockResolvedValue('granted')

    vi.stubGlobal('Notification', ctorSpy)

    expect(await getSystemNotificationPermission()).toBe('granted')
    expect(await requestSystemNotificationPermission()).toBe('granted')

    const sent = await dispatchSystemNotification({
      id: 'n-web-1',
      title: 'Тест',
      body: 'Проверка уведомления'
    })
    expect(sent).toBe(true)
    expect(ctorSpy).toHaveBeenCalledWith(
      'Тест',
      expect.objectContaining({ body: 'Проверка уведомления', tag: 'n-web-1' })
    )
  })

  it('skips dispatch when disabled by user', async () => {
    const ctorSpy = vi.fn()
    ;(ctorSpy as unknown as { permission: string }).permission = 'granted'
    vi.stubGlobal('Notification', ctorSpy)

    setSystemNotificationsEnabled(false)
    const sent = await dispatchSystemNotification({
      id: 'n-disabled',
      title: 'Тест',
      body: 'Не должно отправиться'
    })
    expect(sent).toBe(false)
    expect(ctorSpy).not.toHaveBeenCalled()
  })

  it('schedules Capacitor LocalNotifications on native platform', async () => {
    const scheduleSpy = vi.fn().mockResolvedValue({ notifications: [{ id: 1 }] })
    const checkSpy = vi.fn().mockResolvedValue({ display: 'granted' })
    const addListenerSpy = vi.fn().mockResolvedValue({ remove: vi.fn() })

    vi.stubGlobal('Capacitor', {
      isNativePlatform: () => true,
      Plugins: {
        LocalNotifications: {
          checkPermissions: checkSpy,
          requestPermissions: vi.fn().mockResolvedValue({ display: 'granted' }),
          schedule: scheduleSpy,
          addListener: addListenerSpy
        }
      }
    })

    const sent = await dispatchSystemNotification({
      id: 'cap-1',
      title: 'Семья · Заметка',
      body: 'Павел: Новая задача',
      route: '/notifications'
    })
    expect(sent).toBe(true)
    expect(scheduleSpy).toHaveBeenCalledTimes(1)
    const arg = scheduleSpy.mock.calls[0][0]
    expect(arg.notifications[0]).toMatchObject({
      title: 'Семья · Заметка',
      body: 'Павел: Новая задача',
      extra: { route: '/notifications' }
    })
  })
})
