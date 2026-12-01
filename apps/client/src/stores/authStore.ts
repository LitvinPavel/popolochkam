import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import {
  AuthHttpError,
  consumeSessionFromUrlHash,
  isSupabaseAuthConfigured,
  loadStoredSession,
  refreshSupabaseSession,
  saveStoredSession,
  sendMagicLink as sendMagicLinkApi,
  signInWithPassword as signInWithPasswordApi,
  signOutSupabase,
  signUpWithPassword as signUpWithPasswordApi,
  type SupabaseSession
} from '@/services/auth/supabaseAuth'

export const useAuthStore = defineStore('auth', () => {
  const isAuthEnabled = isSupabaseAuthConfigured()
  const session = ref<SupabaseSession | null>(isAuthEnabled ? loadStoredSession() : null)
  const initialized = ref(false)

  let refreshInFlight: Promise<string> | null = null

  const isAuthenticated = computed(() => !isAuthEnabled || Boolean(session.value?.access_token))
  const userEmail = computed(() => session.value?.user?.email ?? '')
  const userId = computed(() => session.value?.user?.id ?? null)

  async function init(): Promise<void> {
    if (initialized.value) return
    initialized.value = true
    if (!isAuthEnabled) return

    const hashSession = await consumeSessionFromUrlHash()
    if (hashSession) {
      session.value = hashSession
      return
    }

    if (session.value) {
      try {
        await getValidAccessToken()
      } catch {
        // Сохраняем локальную сессию при временном отсутствии сети на старте
      }
    }
  }

  async function refreshTokenSafe(refreshToken: string): Promise<string> {
    if (!refreshInFlight) {
      refreshInFlight = refreshSupabaseSession(refreshToken)
        .then((nextSession) => {
          session.value = nextSession
          return nextSession.access_token
        })
        .catch((err: unknown) => {
          if (err instanceof AuthHttpError && err.isInvalidGrant) {
            session.value = null
            saveStoredSession(null)
            return ''
          }
          // При сетевом сбое, таймауте или 5xx НЕ сбрасываем сессию:
          // пробрасываем ошибку, чтобы очередь повторила попытку позже без 401.
          throw err
        })
        .finally(() => {
          refreshInFlight = null
        })
    }
    return refreshInFlight
  }

  async function getValidAccessToken(forceRefresh = false): Promise<string> {
    if (!isAuthEnabled) {
      return (
        import.meta.env.VITE_API_TOKEN ??
        (typeof localStorage !== 'undefined' ? localStorage.getItem('popolochkam_api_token') ?? '' : '')
      ).trim()
    }

    const current = session.value
    if (!current) return ''

    const nowSec = Math.floor(Date.now() / 1000)
    if (!forceRefresh && current.expires_at - nowSec > 60) {
      return current.access_token
    }

    return refreshTokenSafe(current.refresh_token)
  }

  async function signIn(email: string, password: string): Promise<void> {
    session.value = await signInWithPasswordApi(email.trim(), password)
  }

  async function signUp(email: string, password: string): Promise<{ needsConfirmation: boolean }> {
    const res = await signUpWithPasswordApi(email.trim(), password)
    if (res.session) {
      session.value = res.session
    }
    return { needsConfirmation: res.needsConfirmation }
  }

  async function sendMagicLink(email: string): Promise<void> {
    const redirectTo = typeof window !== 'undefined' ? window.location.origin : undefined
    await sendMagicLinkApi(email.trim(), redirectTo)
  }

  async function signOut(): Promise<void> {
    const token = session.value?.access_token ?? null
    session.value = null
    await signOutSupabase(token)
  }

  return {
    isAuthEnabled,
    session,
    isAuthenticated,
    userEmail,
    userId,
    init,
    getValidAccessToken,
    signIn,
    signUp,
    sendMagicLink,
    signOut
  }
})
