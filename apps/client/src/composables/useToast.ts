import { ref } from 'vue'

export type ToastTone = 'success' | 'info' | 'error'

export interface ToastItem {
  id: number
  tone: ToastTone
  message: string
}

const toasts = ref<ToastItem[]>([])
let nextId = 1

function dismissToast(id: number): void {
  toasts.value = toasts.value.filter((t) => t.id !== id)
}

function showToast(message: string, tone: ToastTone = 'info', durationMs = 3400): void {
  const clean = message.trim()
  if (!clean) return
  const id = nextId++
  toasts.value = [...toasts.value.slice(-3), { id, tone, message: clean }]
  if (durationMs > 0) {
    setTimeout(() => {
      dismissToast(id)
    }, durationMs)
  }
}

export function useToast() {
  return {
    toasts,
    showToast,
    dismissToast,
    success: (message: string, durationMs = 3000) => showToast(message, 'success', durationMs),
    info: (message: string, durationMs = 3000) => showToast(message, 'info', durationMs),
    error: (message: string, durationMs = 4500) => showToast(message, 'error', durationMs)
  }
}
