import { readonly, shallowRef } from 'vue'

const isOpen = shallowRef(false)

export function useSettingsDrawer() {
  function open() {
    isOpen.value = true
  }

  function close() {
    isOpen.value = false
  }

  function toggle() {
    isOpen.value = !isOpen.value
  }

  return {
    isOpen: readonly(isOpen),
    open,
    close,
    toggle
  }
}
