import { shallowRef } from 'vue'
import { registerSW } from 'virtual:pwa-register'

const needRefresh = shallowRef(false)
const isUpdating = shallowRef(false)

let initialized = false
let swRegistration: ServiceWorkerRegistration | undefined
let updateSW: ((reloadPage?: boolean) => Promise<void>) | undefined

export function usePwaUpdate() {
  if (!initialized && typeof window !== 'undefined' && !import.meta.env.VITEST) {
    initialized = true
    updateSW = registerSW({
      immediate: true,
      onNeedRefresh() {
        needRefresh.value = true
      },
      onRegisteredSW(_swUrl, reg) {
        swRegistration = reg
        if (reg) {
          setInterval(() => {
            void reg.update().catch(() => {})
          }, 5 * 60 * 1000)
        }
      }
    })
  }

  async function checkForUpdate(): Promise<boolean> {
    if (!swRegistration) return needRefresh.value
    try {
      await swRegistration.update()
      if (swRegistration.waiting) {
        needRefresh.value = true
      }
    } catch {
      // ignore offline SW check failures
    }
    return needRefresh.value
  }

  async function applyUpdateAndClearCache(): Promise<void> {
    if (isUpdating.value) return
    isUpdating.value = true
    try {
      if (typeof caches !== 'undefined') {
        const keys = await caches.keys()
        await Promise.all(keys.map((key) => caches.delete(key)))
      }
      if (swRegistration) {
        await swRegistration.update().catch(() => {})
      }
      if (updateSW && needRefresh.value) {
        await updateSW(true)
        return
      }
      if (typeof window !== 'undefined') {
        window.location.reload()
      }
    } finally {
      isUpdating.value = false
    }
  }

  return {
    needRefresh,
    isUpdating,
    checkForUpdate,
    applyUpdateAndClearCache
  }
}
