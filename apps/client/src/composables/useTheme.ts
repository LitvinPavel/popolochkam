import { shallowRef, watch } from 'vue'

export type ThemeMode = 'light' | 'dark'

const STORAGE_KEY = 'popolochkam_theme'

function detectInitialTheme(): ThemeMode {
  const saved = localStorage.getItem(STORAGE_KEY)
  if (saved === 'light' || saved === 'dark') return saved
  if (window.matchMedia?.('(prefers-color-scheme: dark)').matches) return 'dark'
  return 'light'
}

const theme = shallowRef<ThemeMode>(detectInitialTheme())

watch(
  theme,
  (mode) => {
    document.documentElement.setAttribute('data-theme', mode)
    localStorage.setItem(STORAGE_KEY, mode)
  },
  { immediate: true }
)

export function useTheme() {
  function setTheme(mode: ThemeMode) {
    theme.value = mode
  }

  function toggleTheme() {
    theme.value = theme.value === 'light' ? 'dark' : 'light'
  }

  return {
    theme,
    setTheme,
    toggleTheme
  }
}
