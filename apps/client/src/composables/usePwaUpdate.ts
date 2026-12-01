import { shallowRef } from 'vue'

const needRefresh = shallowRef(false)
const isUpdating = shallowRef(false)

let initialized = false
let reloading = false
let swRegistration: ServiceWorkerRegistration | undefined

function watchInstallingWorker(worker: ServiceWorker | null): void {
  if (!worker) return
  worker.addEventListener('statechange', () => {
    if (worker.state === 'installed' && navigator.serviceWorker.controller) {
      needRefresh.value = true
    }
  })
}

function attachRegistration(reg: ServiceWorkerRegistration): void {
  swRegistration = reg
  if (reg.waiting && navigator.serviceWorker.controller) {
    needRefresh.value = true
  }
  if (reg.installing) {
    watchInstallingWorker(reg.installing)
  }
  reg.addEventListener('updatefound', () => {
    watchInstallingWorker(reg.installing)
  })
}

export function usePwaUpdate() {
  if (
    !initialized &&
    typeof window !== 'undefined' &&
    'serviceWorker' in navigator &&
    !import.meta.env.VITEST
  ) {
    initialized = true

    if (import.meta.env.PROD) {
      void navigator.serviceWorker
        .register('/sw.js')
        .then((reg) => {
          attachRegistration(reg)
          setInterval(() => {
            void reg.update().catch(() => {})
          }, 5 * 60 * 1000)
        })
        .catch(() => {})
    } else {
      void navigator.serviceWorker
        .getRegistration()
        .then((reg) => {
          if (reg) attachRegistration(reg)
        })
        .catch(() => {})
    }

    if (typeof document !== 'undefined') {
      document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'visible' && swRegistration) {
          void swRegistration.update().catch(() => {})
        }
      })
    }
  }

  async function checkForUpdate(): Promise<boolean> {
    if (!swRegistration) return needRefresh.value
    try {
      await swRegistration.update()
      if (swRegistration.waiting && navigator.serviceWorker.controller) {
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

      if (swRegistration?.waiting && 'serviceWorker' in navigator) {
        const reloadOnce = () => {
          if (reloading) return
          reloading = true
          window.location.reload()
        }
        navigator.serviceWorker.addEventListener('controllerchange', reloadOnce, { once: true })
        swRegistration.waiting.postMessage({ type: 'SKIP_WAITING' })
        setTimeout(reloadOnce, 500)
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
