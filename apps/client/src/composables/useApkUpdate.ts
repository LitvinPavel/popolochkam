import { shallowRef } from 'vue'
import {
  APK_UPDATE_ACTION_ID,
  APK_UPDATE_ACTION_TYPE_ID,
  dispatchSystemNotification
} from '@/services/notifications/LocalNotificationService'

const NOTIFIED_APK_VERSION_KEY = 'popolochkam_notified_apk_version_v1'
const DISMISSED_APK_VERSION_KEY = 'popolochkam_dismissed_apk_version_v1'
const DEFAULT_APK_URL = '/downloads/popolochkam.apk'
const DEFAULT_APK_VERSION_URL = '/downloads/apk-version.json'

export interface ApkVersionManifest {
  version: string
  apkUrl?: string
  notes?: string
}

const hasApkUpdate = shallowRef(false)
const apkUpdateDismissed = shallowRef(false)
const checkingApkUpdate = shallowRef(false)
const apkFileAvailable = shallowRef<boolean | null>(null)
const latestApkVersion = shallowRef<string | null>(null)
const latestApkUrl = shallowRef<string>(resolveDefaultApkUrl())
const releaseNotes = shallowRef<string>('')

function resolveDefaultApkUrl(): string {
  const custom = import.meta.env.VITE_ANDROID_APK_URL?.trim()
  return custom || DEFAULT_APK_URL
}

function resolveApkVersionUrl(): string {
  const custom = import.meta.env.VITE_APK_VERSION_URL?.trim()
  return custom || DEFAULT_APK_VERSION_URL
}

export function resolveAbsoluteApkUrl(rawUrl?: string): string {
  const target = (rawUrl || latestApkUrl.value || resolveDefaultApkUrl()).trim()
  if (!target) return ''
  if (/^https?:\/\//i.test(target)) return target
  if (typeof window !== 'undefined' && window.location?.origin) {
    try {
      return new URL(target, window.location.origin).toString()
    } catch {
      return target
    }
  }
  return target
}

export function getCurrentAppVersion(): string {
  const fromEnv = import.meta.env.VITE_APP_VERSION?.trim()
  if (fromEnv) return fromEnv
  if (typeof __APP_VERSION__ !== 'undefined' && __APP_VERSION__) {
    return __APP_VERSION__
  }
  return '0.1.0'
}

export function compareSemver(a: string, b: string): number {
  const parse = (raw: string): number[] =>
    raw
      .trim()
      .replace(/^v/i, '')
      .split('-')[0]
      .split('.')
      .map((part) => {
        const num = Number.parseInt(part, 10)
        return Number.isFinite(num) ? num : 0
      })

  const pa = parse(a)
  const pb = parse(b)
  const len = Math.max(pa.length, pb.length, 3)

  for (let i = 0; i < len; i += 1) {
    const va = pa[i] ?? 0
    const vb = pb[i] ?? 0
    if (va > vb) return 1
    if (va < vb) return -1
  }
  return 0
}

function readStorage(key: string): string | null {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}

function writeStorage(key: string, value: string): void {
  try {
    localStorage.setItem(key, value)
  } catch {
    // ignore storage errors
  }
}

export async function checkApkFileAvailability(
  overrideUrl?: string,
  fetchFn: typeof fetch = fetch
): Promise<boolean> {
  const url = resolveAbsoluteApkUrl(overrideUrl)
  if (!url) {
    apkFileAvailable.value = false
    return false
  }
  try {
    const response = await fetchFn(url, { method: 'HEAD', cache: 'no-store' })
    const contentType = response.headers?.get?.('content-type') || ''
    const isHtmlFallback = contentType.toLowerCase().includes('text/html')
    const ok = response.ok && !isHtmlFallback
    apkFileAvailable.value = ok
    return ok
  } catch {
    // На сторонних доменах без CORS HEAD может падать — не блокируем внешние URL
    const isExternal = /^https?:\/\//i.test(overrideUrl || latestApkUrl.value || '')
    apkFileAvailable.value = isExternal ? true : false
    return apkFileAvailable.value
  }
}

export function startApkUpdate(overrideUrl?: string): void {
  const url = resolveAbsoluteApkUrl(overrideUrl)
  if (!url || typeof window === 'undefined') return

  if (typeof document !== 'undefined') {
    const link = document.createElement('a')
    link.href = url
    link.download = 'popolochkam.apk'
    link.target = '_blank'
    link.rel = 'noopener noreferrer'
    link.style.display = 'none'
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    return
  }

  window.open(url, '_blank', 'noopener,noreferrer')
}

export async function checkForApkUpdate(options?: {
  forceNotify?: boolean
  fetchFn?: typeof fetch
}): Promise<boolean> {
  if (checkingApkUpdate.value) return hasApkUpdate.value
  checkingApkUpdate.value = true

  try {
    const fetcher = options?.fetchFn ?? fetch
    const versionUrl = resolveApkVersionUrl()
    const separator = versionUrl.includes('?') ? '&' : '?'
    const response = await fetcher(`${versionUrl}${separator}t=${Date.now()}`, {
      cache: 'no-store'
    })
    if (!response.ok) return false

    const manifest = (await response.json()) as Partial<ApkVersionManifest>
    const remoteVersion = typeof manifest.version === 'string' ? manifest.version.trim() : ''
    if (!remoteVersion) return false

    const nextApkUrl =
      (typeof manifest.apkUrl === 'string' && manifest.apkUrl.trim()) || resolveDefaultApkUrl()
    latestApkUrl.value = nextApkUrl

    const currentVersion = getCurrentAppVersion()
    if (compareSemver(remoteVersion, currentVersion) <= 0) {
      hasApkUpdate.value = false
      latestApkVersion.value = remoteVersion
      return false
    }

    const notes = typeof manifest.notes === 'string' ? manifest.notes.trim() : ''

    latestApkVersion.value = remoteVersion
    releaseNotes.value = notes
    hasApkUpdate.value = true
    apkUpdateDismissed.value = readStorage(DISMISSED_APK_VERSION_KEY) === remoteVersion

    const alreadyNotified = readStorage(NOTIFIED_APK_VERSION_KEY) === remoteVersion
    if (options?.forceNotify || !alreadyNotified) {
      const body = notes
        ? `Версия ${remoteVersion}: ${notes}`
        : `Версия ${remoteVersion} готова к установке`
      const sent = await dispatchSystemNotification({
        id: `apk-update-${remoteVersion}`,
        title: 'Доступно обновление «По полочкам»',
        body,
        route: '/settings/profile',
        tag: `apk-update-${remoteVersion}`,
        actionTypeId: APK_UPDATE_ACTION_TYPE_ID,
        actions: [{ action: APK_UPDATE_ACTION_ID, title: 'Обновить' }],
        extra: {
          action: APK_UPDATE_ACTION_ID,
          version: remoteVersion,
          apkUrl: nextApkUrl
        }
      })
      if (sent) {
        writeStorage(NOTIFIED_APK_VERSION_KEY, remoteVersion)
      }
    }

    return true
  } catch {
    return false
  } finally {
    checkingApkUpdate.value = false
  }
}

export function dismissApkBanner(): void {
  apkUpdateDismissed.value = true
  if (latestApkVersion.value) {
    writeStorage(DISMISSED_APK_VERSION_KEY, latestApkVersion.value)
  }
}

export function resetApkUpdateStateForTests(): void {
  hasApkUpdate.value = false
  apkUpdateDismissed.value = false
  checkingApkUpdate.value = false
  apkFileAvailable.value = null
  latestApkVersion.value = null
  latestApkUrl.value = resolveDefaultApkUrl()
  releaseNotes.value = ''
}

export function useApkUpdate() {
  return {
    currentAppVersion: getCurrentAppVersion(),
    hasApkUpdate,
    apkUpdateDismissed,
    checkingApkUpdate,
    apkFileAvailable,
    latestApkVersion,
    latestApkUrl,
    releaseNotes,
    resolveAbsoluteApkUrl,
    checkApkFileAvailability,
    checkForApkUpdate,
    startApkUpdate,
    dismissApkBanner
  }
}
