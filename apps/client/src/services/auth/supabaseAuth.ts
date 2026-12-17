export interface SupabaseUser {
  id: string
  email?: string
  role?: string
}

export interface SupabaseSession {
  access_token: string
  refresh_token: string
  expires_at: number
  user: SupabaseUser
}

export class AuthHttpError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'AuthHttpError'
    this.status = status
  }

  get isInvalidGrant(): boolean {
    return this.status === 400 || this.status === 401 || this.status === 403
  }
}

const SESSION_STORAGE_KEY = 'popolochkam_supabase_session'
const AUTH_TIMEOUT_MS = 10_000

export function getSupabaseConfig(): { url: string; anonKey: string } {
  const url = (import.meta.env.VITE_SUPABASE_URL ?? '').trim().replace(/\/+$/, '')
  const anonKey = (import.meta.env.VITE_SUPABASE_ANON_KEY ?? '').trim()
  return { url, anonKey }
}

function getAuthEndpointBase(): { base: string; useProxy: boolean } {
  const configuredApiBase = (
    import.meta.env.VITE_API_BASE_URL || (import.meta.env.PROD ? '/api' : '')
  )
    .trim()
    .replace(/\/+$/, '')

  if (configuredApiBase) {
    if (configuredApiBase.endsWith('/api/v1')) {
      return { base: `${configuredApiBase.slice(0, -'/api/v1'.length)}/api/auth`, useProxy: true }
    }
    if (configuredApiBase === '/api' || configuredApiBase.endsWith('/api')) {
      return { base: `${configuredApiBase}/auth`, useProxy: true }
    }
    return { base: `${configuredApiBase}/api/auth`, useProxy: true }
  }

  const { url } = getSupabaseConfig()
  return { base: `${url}/auth/v1`, useProxy: false }
}

export function isSupabaseAuthConfigured(): boolean {
  if (import.meta.env.PROD) return true
  if ((import.meta.env.VITE_API_BASE_URL ?? '').trim()) return true
  const { url, anonKey } = getSupabaseConfig()
  return Boolean(url && anonKey)
}

export function loadStoredSession(): SupabaseSession | null {
  if (typeof localStorage === 'undefined') return null
  try {
    const raw = localStorage.getItem(SESSION_STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as SupabaseSession
    if (!parsed?.access_token || !parsed?.refresh_token) return null
    return parsed
  } catch {
    return null
  }
}

export function saveStoredSession(session: SupabaseSession | null): void {
  if (typeof localStorage === 'undefined') return
  try {
    if (!session) {
      localStorage.removeItem(SESSION_STORAGE_KEY)
    } else {
      localStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(session))
    }
  } catch {
    // ignore storage quota errors
  }
}

async function fetchWithTimeout(
  input: string,
  init: RequestInit,
  timeoutMs = AUTH_TIMEOUT_MS
): Promise<Response> {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), timeoutMs)
  try {
    return await fetch(input, { ...init, signal: controller.signal })
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new Error('Таймаут запроса авторизации. Проверьте соединение.')
    }
    throw err
  } finally {
    clearTimeout(timer)
  }
}

function normalizeSessionResponse(data: Record<string, unknown>): SupabaseSession | null {
  const accessToken = typeof data.access_token === 'string' ? data.access_token : ''
  const refreshToken = typeof data.refresh_token === 'string' ? data.refresh_token : ''
  if (!accessToken || !refreshToken) return null

  const expiresIn = typeof data.expires_in === 'number' ? data.expires_in : 3600
  const expiresAt =
    typeof data.expires_at === 'number'
      ? data.expires_at
      : Math.floor(Date.now() / 1000) + expiresIn

  const rawUser = (data.user as Record<string, unknown> | undefined) ?? {}
  return {
    access_token: accessToken,
    refresh_token: refreshToken,
    expires_at: expiresAt,
    user: {
      id: typeof rawUser.id === 'string' ? rawUser.id : '',
      email: typeof rawUser.email === 'string' ? rawUser.email : undefined,
      role: typeof rawUser.role === 'string' ? rawUser.role : undefined
    }
  }
}

async function authRequest(path: string, body: Record<string, unknown>): Promise<Record<string, unknown>> {
  const { anonKey } = getSupabaseConfig()
  const { base, useProxy } = getAuthEndpointBase()
  const headers: Record<string, string> = {
    'Content-Type': 'application/json'
  }
  if (!useProxy && anonKey) {
    headers.apikey = anonKey
  }

  const response = await fetchWithTimeout(`${base}${path}`, {
    method: 'POST',
    headers,
    body: JSON.stringify(body)
  })

  const json = (await response.json().catch(() => ({}))) as Record<string, unknown>
  if (!response.ok) {
    const message =
      (typeof json.error_description === 'string' && json.error_description) ||
      (typeof json.msg === 'string' && json.msg) ||
      (typeof json.detail === 'string' && json.detail) ||
      (typeof json.message === 'string' && json.message) ||
      `Ошибка авторизации (${response.status})`
    throw new AuthHttpError(response.status, message)
  }
  return json
}

export async function signInWithPassword(email: string, password: string): Promise<SupabaseSession> {
  const data = await authRequest('/token?grant_type=password', { email, password })
  const session = normalizeSessionResponse(data)
  if (!session) throw new Error('Не удалось получить сессию от сервера')
  saveStoredSession(session)
  return session
}

export async function signUpWithPassword(
  email: string,
  password: string
): Promise<{ session: SupabaseSession | null; needsConfirmation: boolean }> {
  const data = await authRequest('/signup', { email, password })
  const session = normalizeSessionResponse(data)
  if (session) {
    saveStoredSession(session)
    return { session, needsConfirmation: false }
  }
  return { session: null, needsConfirmation: true }
}

export async function sendMagicLink(email: string, redirectTo?: string): Promise<void> {
  await authRequest('/otp', {
    email,
    create_user: true,
    ...(redirectTo ? { options: { email_redirect_to: redirectTo } } : {})
  })
}

export async function refreshSupabaseSession(refreshToken: string): Promise<SupabaseSession> {
  const data = await authRequest('/token?grant_type=refresh_token', {
    refresh_token: refreshToken
  })
  const session = normalizeSessionResponse(data)
  if (!session) {
    saveStoredSession(null)
    throw new AuthHttpError(401, 'Сессия истекла, войдите снова')
  }
  saveStoredSession(session)
  return session
}

export async function signOutSupabase(accessToken: string | null): Promise<void> {
  const { anonKey } = getSupabaseConfig()
  const { base, useProxy } = getAuthEndpointBase()
  saveStoredSession(null)
  if (!accessToken) return
  try {
    const headers: Record<string, string> = {
      Authorization: `Bearer ${accessToken}`
    }
    if (!useProxy && anonKey) {
      headers.apikey = anonKey
    }
    await fetchWithTimeout(`${base}/logout`, {
      method: 'POST',
      headers
    })
  } catch {
    // ignore network error on logout
  }
}

export async function consumeSessionFromUrlHash(): Promise<SupabaseSession | null> {
  if (typeof window === 'undefined' || !window.location.hash) return null
  const hash = window.location.hash.replace(/^#/, '')
  const params = new URLSearchParams(hash)
  const accessToken = params.get('access_token')
  const refreshToken = params.get('refresh_token')
  if (!accessToken || !refreshToken) return null

  const expiresIn = Number(params.get('expires_in') ?? '3600')
  const expiresAt = Math.floor(Date.now() / 1000) + (Number.isFinite(expiresIn) ? expiresIn : 3600)

  const { anonKey } = getSupabaseConfig()
  const { base, useProxy } = getAuthEndpointBase()
  let user: SupabaseUser = { id: '' }
  try {
    const headers: Record<string, string> = {
      Authorization: `Bearer ${accessToken}`
    }
    if (!useProxy && anonKey) {
      headers.apikey = anonKey
    }
    const resp = await fetchWithTimeout(`${base}/user`, { headers })
    if (resp.ok) {
      const u = (await resp.json()) as Record<string, unknown>
      user = {
        id: typeof u.id === 'string' ? u.id : '',
        email: typeof u.email === 'string' ? u.email : undefined,
        role: typeof u.role === 'string' ? u.role : undefined
      }
    }
  } catch {
    // ignore user fetch failure
  }

  const session: SupabaseSession = {
    access_token: accessToken,
    refresh_token: refreshToken,
    expires_at: expiresAt,
    user
  }
  saveStoredSession(session)
  window.history.replaceState(null, '', window.location.pathname + window.location.search)
  return session
}
