import { Capacitor, registerPlugin, type PluginListenerHandle } from '@capacitor/core'

export type SpeechSessionState = 'idle' | 'starting' | 'listening' | 'stopping' | 'error'

export interface SpeechTranscriptEvent {
  /** Combined display text (finalText + interimText). */
  transcript: string
  /** Confirmed final text accumulated during the session. */
  finalText: string
  /** Live unstable phrase currently being spoken. */
  interimText: string
  /** True when the latest update finalized a segment. */
  isFinal: boolean
}

export interface SpeechStartOptions {
  lang?: string
  interimResults?: boolean
  continuous?: boolean
}

export interface SpeechAdapterCallbacks {
  onTranscript: (event: SpeechTranscriptEvent) => void
  onStateChange: (state: SpeechSessionState) => void
  onError: (message: string) => void
}

export interface SpeechAdapter {
  readonly mode: 'web' | 'capacitor' | 'unsupported'
  isSupported(): boolean
  start(options: SpeechStartOptions, callbacks: SpeechAdapterCallbacks): Promise<void>
  stop(): Promise<string>
  cancel(): Promise<void>
}

// --- Web Speech API minimal types (avoids relying on DOM lib extensions) ---

interface WebSpeechAlternative {
  transcript: string
  confidence: number
}

interface WebSpeechResult {
  readonly isFinal: boolean
  readonly length: number
  [index: number]: WebSpeechAlternative
}

interface WebSpeechResultList {
  readonly length: number
  [index: number]: WebSpeechResult
}

interface WebSpeechRecognitionEvent extends Event {
  readonly resultIndex: number
  readonly results: WebSpeechResultList
}

interface WebSpeechRecognitionErrorEvent extends Event {
  readonly error: string
  readonly message?: string
}

interface WebSpeechRecognitionInstance extends EventTarget {
  lang: string
  continuous: boolean
  interimResults: boolean
  maxAlternatives: number
  onstart: ((ev: Event) => void) | null
  onresult: ((ev: WebSpeechRecognitionEvent) => void) | null
  onerror: ((ev: WebSpeechRecognitionErrorEvent) => void) | null
  onend: ((ev: Event) => void) | null
  start(): void
  stop(): void
  abort(): void
}

type WebSpeechRecognitionConstructor = new () => WebSpeechRecognitionInstance

interface WindowWithSpeech extends Window {
  SpeechRecognition?: WebSpeechRecognitionConstructor
  webkitSpeechRecognition?: WebSpeechRecognitionConstructor
}

function getWebSpeechConstructor(): WebSpeechRecognitionConstructor | null {
  if (typeof window === 'undefined') return null
  const w = window as WindowWithSpeech
  return w.SpeechRecognition || w.webkitSpeechRecognition || null
}

export function isIosWebKit(): boolean {
  if (typeof navigator === 'undefined') return false
  const ua = navigator.userAgent || ''
  if (/iPad|iPhone|iPod/.test(ua)) return true
  return navigator.platform === 'MacIntel' && (navigator.maxTouchPoints || 0) > 1
}

function joinSegments(a: string, b: string): string {
  const left = a.trim()
  const right = b.trim()
  if (!left) return right
  if (!right) return left
  return `${left} ${right}`
}

function mapWebSpeechError(code: string): string {
  switch (code) {
    case 'not-allowed':
    case 'service-not-allowed':
      return 'Нет доступа к микрофону. Разрешите доступ в настройках браузера.'
    case 'audio-capture':
      return 'Микрофон не найден или занят другим приложением.'
    case 'network':
      return 'Ошибка сети при распознавании речи.'
    case 'no-speech':
      return 'Речь не обнаружена.'
    case 'language-not-supported':
      return 'Выбранный язык распознавания не поддерживается.'
    default:
      return 'Не удалось распознать речь. Попробуйте ещё раз.'
  }
}

export class WebSpeechAdapter implements SpeechAdapter {
  readonly mode = 'web' as const
  private recognition: WebSpeechRecognitionInstance | null = null
  private callbacks: SpeechAdapterCallbacks | null = null
  private options: SpeechStartOptions = {}
  private committedFinal = ''
  private currentInterim = ''
  private shouldKeepListening = false
  private restartTimer: number | null = null
  private sessionFinalized = ''

  isSupported(): boolean {
    return getWebSpeechConstructor() !== null
  }

  private clearRestartTimer() {
    if (this.restartTimer !== null) {
      window.clearTimeout(this.restartTimer)
      this.restartTimer = null
    }
  }

  private emitTranscript(isFinal: boolean) {
    const finalText = joinSegments(this.committedFinal, this.sessionFinalized)
    const interimText = this.currentInterim.trim()
    this.callbacks?.onTranscript({
      transcript: joinSegments(finalText, interimText),
      finalText,
      interimText,
      isFinal
    })
  }

  private startInstance() {
    const Ctor = getWebSpeechConstructor()
    if (!Ctor) {
      this.callbacks?.onError('Браузер не поддерживает потоковое распознавание речи.')
      this.callbacks?.onStateChange('error')
      return
    }

    const ios = isIosWebKit()
    const rec = new Ctor()
    rec.lang = this.options.lang || 'ru-RU'
    rec.interimResults = this.options.interimResults !== false
    // On iOS Safari PWA, continuous=true often stalls without finalizing results.
    // Use continuous=false and cleanly restart on `onend` while listening is active.
    rec.continuous = ios ? false : this.options.continuous !== false
    rec.maxAlternatives = 1

    rec.onstart = () => {
      this.callbacks?.onStateChange('listening')
    }

    rec.onresult = (event: WebSpeechRecognitionEvent) => {
      let finalized = ''
      let interim = ''
      for (let i = 0; i < event.results.length; i += 1) {
        const res = event.results[i]
        const alt = res?.[0]
        const text = (alt?.transcript || '').trim()
        if (!text) continue
        if (res.isFinal) finalized = joinSegments(finalized, text)
        else interim = joinSegments(interim, text)
      }
      this.sessionFinalized = finalized
      this.currentInterim = interim
      this.emitTranscript(!interim && Boolean(finalized))
    }

    rec.onerror = (event: WebSpeechRecognitionErrorEvent) => {
      const errCode = event?.error || ''
      if (errCode === 'aborted') return
      if (this.shouldKeepListening && errCode === 'no-speech') {
        return
      }
      this.shouldKeepListening = false
      this.clearRestartTimer()
      this.callbacks?.onError(mapWebSpeechError(errCode))
      this.callbacks?.onStateChange('error')
    }

    rec.onend = () => {
      if (this.sessionFinalized || this.currentInterim) {
        this.committedFinal = joinSegments(
          this.committedFinal,
          this.sessionFinalized || this.currentInterim
        )
        this.sessionFinalized = ''
        this.currentInterim = ''
        this.emitTranscript(true)
      }
      if (this.shouldKeepListening) {
        this.clearRestartTimer()
        this.restartTimer = window.setTimeout(() => {
          if (this.shouldKeepListening) {
            try {
              this.startInstance()
            } catch {
              this.shouldKeepListening = false
              this.callbacks?.onStateChange('idle')
            }
          }
        }, ios ? 200 : 120)
      } else {
        this.recognition = null
        this.callbacks?.onStateChange('idle')
      }
    }

    this.recognition = rec
    rec.start()
  }

  async start(options: SpeechStartOptions, callbacks: SpeechAdapterCallbacks): Promise<void> {
    if (!this.isSupported()) {
      const msg = 'Браузер не поддерживает распознавание речи. Используйте Safari/Chrome или APK.'
      callbacks.onError(msg)
      callbacks.onStateChange('error')
      throw new Error(msg)
    }
    await this.cancel()
    this.options = options
    this.callbacks = callbacks
    this.committedFinal = ''
    this.sessionFinalized = ''
    this.currentInterim = ''
    this.shouldKeepListening = true
    callbacks.onStateChange('starting')
    this.startInstance()
  }

  async stop(): Promise<string> {
    this.shouldKeepListening = false
    this.clearRestartTimer()
    const snapshot = joinSegments(
      joinSegments(this.committedFinal, this.sessionFinalized),
      this.currentInterim
    )
    const rec = this.recognition
    this.recognition = null
    if (rec) {
      this.callbacks?.onStateChange('stopping')
      try {
        // On iOS Safari, abort() releases the microphone session more reliably than stop().
        if (isIosWebKit()) rec.abort()
        else rec.stop()
      } catch {
        // ignore stop race errors
      }
    }
    this.committedFinal = snapshot
    this.sessionFinalized = ''
    this.currentInterim = ''
    this.callbacks?.onStateChange('idle')
    return snapshot
  }

  async cancel(): Promise<void> {
    this.shouldKeepListening = false
    this.clearRestartTimer()
    const rec = this.recognition
    this.recognition = null
    if (rec) {
      try {
        rec.abort()
      } catch {
        // ignore abort errors
      }
    }
    this.committedFinal = ''
    this.sessionFinalized = ''
    this.currentInterim = ''
    this.callbacks?.onStateChange('idle')
  }
}

// --- Capacitor native SpeechRecognition plugin adapter ---

interface CapacitorSpeechRecognitionPlugin {
  available(): Promise<{ available: boolean }>
  checkPermissions(): Promise<{ speechRecognition: string }>
  requestPermissions(): Promise<{ speechRecognition: string }>
  start(options: {
    language?: string
    maxResults?: number
    partialResults?: boolean
    popup?: boolean
  }): Promise<{ matches?: string[]; started?: boolean }>
  stop(): Promise<void>
  cancel?(): Promise<void>
  addListener(
    eventName: 'partialResults',
    listenerFunc: (data: { matches?: string[]; isFinal?: boolean }) => void
  ): Promise<PluginListenerHandle>
  addListener(
    eventName: 'listeningState',
    listenerFunc: (data: { status: 'started' | 'stopped' }) => void
  ): Promise<PluginListenerHandle>
  addListener(
    eventName: 'speechError',
    listenerFunc: (data: { code?: number; message?: string }) => void
  ): Promise<PluginListenerHandle>
}

const NativeSpeechRecognition =
  registerPlugin<CapacitorSpeechRecognitionPlugin>('SpeechRecognition')

export class CapacitorSpeechAdapter implements SpeechAdapter {
  readonly mode = 'capacitor' as const
  private callbacks: SpeechAdapterCallbacks | null = null
  private listeners: PluginListenerHandle[] = []
  private committedFinal = ''
  private currentInterim = ''
  private isActive = false

  isSupported(): boolean {
    return Capacitor.isNativePlatform()
  }

  private async clearListeners() {
    const handles = this.listeners
    this.listeners = []
    for (const h of handles) {
      try {
        await h.remove()
      } catch {
        // ignore cleanup errors
      }
    }
  }

  private emitTranscript(isFinal: boolean) {
    this.callbacks?.onTranscript({
      transcript: joinSegments(this.committedFinal, this.currentInterim),
      finalText: this.committedFinal,
      interimText: this.currentInterim,
      isFinal
    })
  }

  async start(options: SpeechStartOptions, callbacks: SpeechAdapterCallbacks): Promise<void> {
    this.callbacks = callbacks
    this.committedFinal = ''
    this.currentInterim = ''
    callbacks.onStateChange('starting')

    const { available } = await NativeSpeechRecognition.available()
    if (!available) {
      const msg = 'Распознавание речи недоступно на этом устройстве.'
      callbacks.onError(msg)
      callbacks.onStateChange('error')
      throw new Error(msg)
    }

    let perm = await NativeSpeechRecognition.checkPermissions()
    if (perm.speechRecognition !== 'granted') {
      perm = await NativeSpeechRecognition.requestPermissions()
    }
    if (perm.speechRecognition !== 'granted') {
      const msg = 'Нет разрешения на запись аудио.'
      callbacks.onError(msg)
      callbacks.onStateChange('error')
      throw new Error(msg)
    }

    await this.clearListeners()

    const partialHandle = await NativeSpeechRecognition.addListener('partialResults', (data) => {
      const text = (data?.matches?.[0] || '').trim()
      if (!text) return
      if (data.isFinal) {
        this.committedFinal = joinSegments(this.committedFinal, text)
        this.currentInterim = ''
        this.emitTranscript(true)
      } else {
        this.currentInterim = text
        this.emitTranscript(false)
      }
    })

    const stateHandle = await NativeSpeechRecognition.addListener('listeningState', (data) => {
      if (data.status === 'started') {
        this.isActive = true
        this.callbacks?.onStateChange('listening')
      } else if (data.status === 'stopped') {
        this.isActive = false
        this.callbacks?.onStateChange('idle')
      }
    })

    const errorHandle = await NativeSpeechRecognition.addListener('speechError', (data) => {
      this.callbacks?.onError(data?.message || 'Ошибка распознавания речи.')
      this.callbacks?.onStateChange('error')
    })

    this.listeners = [partialHandle, stateHandle, errorHandle]
    this.isActive = true

    await NativeSpeechRecognition.start({
      language: options.lang || 'ru-RU',
      maxResults: 5,
      partialResults: options.interimResults !== false,
      popup: false
    })
    callbacks.onStateChange('listening')
  }

  async stop(): Promise<string> {
    const snapshot = joinSegments(this.committedFinal, this.currentInterim)
    if (this.isActive) {
      this.callbacks?.onStateChange('stopping')
      try {
        await NativeSpeechRecognition.stop()
      } catch {
        // ignore stop errors
      }
    }
    this.isActive = false
    await this.clearListeners()
    this.committedFinal = snapshot
    this.currentInterim = ''
    this.callbacks?.onStateChange('idle')
    return snapshot
  }

  async cancel(): Promise<void> {
    this.isActive = false
    try {
      if (NativeSpeechRecognition.cancel) await NativeSpeechRecognition.cancel()
      else await NativeSpeechRecognition.stop()
    } catch {
      // ignore cancel errors
    }
    await this.clearListeners()
    this.committedFinal = ''
    this.currentInterim = ''
    this.callbacks?.onStateChange('idle')
  }
}

export class SpeechService {
  private readonly adapter: SpeechAdapter

  constructor(adapter?: SpeechAdapter) {
    if (adapter) {
      this.adapter = adapter
    } else if (Capacitor.isNativePlatform()) {
      this.adapter = new CapacitorSpeechAdapter()
    } else {
      this.adapter = new WebSpeechAdapter()
    }
  }

  get mode(): SpeechAdapter['mode'] {
    return this.adapter.mode
  }

  isSupported(): boolean {
    return this.adapter.isSupported()
  }

  start(options: SpeechStartOptions, callbacks: SpeechAdapterCallbacks): Promise<void> {
    return this.adapter.start(options, callbacks)
  }

  stop(): Promise<string> {
    return this.adapter.stop()
  }

  cancel(): Promise<void> {
    return this.adapter.cancel()
  }
}
