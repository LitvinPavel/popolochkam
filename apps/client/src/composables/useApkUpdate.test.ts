import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  checkApkFileAvailability,
  checkForApkUpdate,
  compareSemver,
  dismissApkBanner,
  resetApkUpdateStateForTests,
  resolveAbsoluteApkUrl,
  useApkUpdate
} from './useApkUpdate'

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

describe('useApkUpdate', () => {
  beforeEach(() => {
    vi.stubGlobal('localStorage', createMemoryStorage())
    vi.stubGlobal('window', globalThis)
    vi.stubGlobal('location', { origin: 'http://localhost:5173' })
    resetApkUpdateStateForTests()
    vi.restoreAllMocks()
  })

  it('compares semver strings accurately', () => {
    expect(compareSemver('0.2.0', '0.1.0')).toBe(1)
    expect(compareSemver('v1.0.0', '0.9.9')).toBe(1)
    expect(compareSemver('0.1.0', '0.1.0')).toBe(0)
    expect(compareSemver('0.1.0', '0.1.1')).toBe(-1)
  })

  it('resolves relative APK path to full absolute URL', () => {
    expect(resolveAbsoluteApkUrl('/downloads/popolochkam.apk')).toBe(
      'http://localhost:5173/downloads/popolochkam.apk'
    )
    expect(resolveAbsoluteApkUrl('http://localhost:8000/files/app.apk')).toBe(
      'http://localhost:8000/files/app.apk'
    )
  })

  it('checks APK file availability and rejects HTML 404 fallback', async () => {
    const htmlFetch = vi.fn().mockResolvedValue({
      ok: true,
      headers: new Headers({ 'content-type': 'text/html; charset=utf-8' })
    })
    expect(
      await checkApkFileAvailability('/downloads/popolochkam.apk', htmlFetch as unknown as typeof fetch)
    ).toBe(false)

    const apkFetch = vi.fn().mockResolvedValue({
      ok: true,
      headers: new Headers({ 'content-type': 'application/vnd.android.package-archive' })
    })
    expect(
      await checkApkFileAvailability('/downloads/popolochkam.apk', apkFetch as unknown as typeof fetch)
    ).toBe(true)
  })

  it('detects newer APK version and dispatches system notification once', async () => {
    const notifSpy = vi.fn().mockImplementation(() => ({ close: vi.fn(), onclick: null }))
    ;(notifSpy as unknown as { permission: string }).permission = 'granted'
    vi.stubGlobal('Notification', notifSpy)

    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        version: '0.2.0',
        apkUrl: '/downloads/popolochkam-0.2.0.apk',
        notes: 'Уведомления о новой версии'
      })
    })

    const hasUpdate = await checkForApkUpdate({ fetchFn: fetchMock as unknown as typeof fetch })
    const state = useApkUpdate()

    expect(hasUpdate).toBe(true)
    expect(state.hasApkUpdate.value).toBe(true)
    expect(state.latestApkVersion.value).toBe('0.2.0')
    expect(state.latestApkUrl.value).toBe('/downloads/popolochkam-0.2.0.apk')
    expect(notifSpy).toHaveBeenCalledTimes(1)
    expect(notifSpy).toHaveBeenCalledWith(
      'Доступно обновление «По полочкам»',
      expect.objectContaining({
        body: 'Версия 0.2.0: Уведомления о новой версии'
      })
    )

    await checkForApkUpdate({ fetchFn: fetchMock as unknown as typeof fetch })
    expect(notifSpy).toHaveBeenCalledTimes(1)
  })

  it('does not flag update when remote version matches current', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        version: '0.1.0',
        apkUrl: '/downloads/popolochkam.apk'
      })
    })

    const hasUpdate = await checkForApkUpdate({ fetchFn: fetchMock as unknown as typeof fetch })
    expect(hasUpdate).toBe(false)
    expect(useApkUpdate().hasApkUpdate.value).toBe(false)
  })

  it('dismisses banner and remembers dismissed version', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        version: '0.3.0',
        apkUrl: '/downloads/popolochkam.apk'
      })
    })

    await checkForApkUpdate({ fetchFn: fetchMock as unknown as typeof fetch })
    dismissApkBanner()
    expect(useApkUpdate().apkUpdateDismissed.value).toBe(true)

    await checkForApkUpdate({ fetchFn: fetchMock as unknown as typeof fetch })
    expect(useApkUpdate().apkUpdateDismissed.value).toBe(true)
  })
})
