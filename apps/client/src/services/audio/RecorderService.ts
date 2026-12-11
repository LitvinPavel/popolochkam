export interface RecordedAudio {
  blob: Blob
  mimeType: string
  durationSec: number
}

const MIME_CANDIDATES = [
  'audio/ogg;codecs=opus',
  'audio/webm;codecs=opus',
  'audio/webm',
  'audio/mp4'
]

export function pickSupportedMimeType(): string {
  if (typeof MediaRecorder === 'undefined') return 'audio/webm'
  for (const mime of MIME_CANDIDATES) {
    if (typeof MediaRecorder.isTypeSupported === 'function' && MediaRecorder.isTypeSupported(mime)) {
      return mime
    }
  }
  return ''
}

export class RecorderService {
  private mediaRecorder: MediaRecorder | null = null
  private stream: MediaStream | null = null
  private audioContext: AudioContext | null = null
  private analyser: AnalyserNode | null = null
  private chunks: Blob[] = []
  private segmentStartedAt = 0
  private accumulatedMs = 0
  private mimeType = 'audio/webm'
  private wakeLock: WakeLockSentinel | null = null

  get isPaused(): boolean {
    return this.mediaRecorder?.state === 'paused'
  }

  async start(): Promise<void> {
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      throw new Error('Запись аудио недоступна в текущем браузере или без HTTPS.')
    }

    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true
        }
      })
    } catch (err) {
      if (err instanceof DOMException && err.name === 'NotAllowedError') {
        throw new Error('Нет доступа к микрофону. Разрешите запись в настройках браузера.')
      }
      if (err instanceof DOMException && err.name === 'NotFoundError') {
        throw new Error('Микрофон не найден.')
      }
      throw new Error('Не удалось запустить микрофон.')
    }

    this.mimeType = pickSupportedMimeType()
    const options: MediaRecorderOptions = this.mimeType ? { mimeType: this.mimeType } : {}

    this.chunks = []
    this.accumulatedMs = 0
    this.mediaRecorder = new MediaRecorder(this.stream, options)
    this.mimeType = this.mediaRecorder.mimeType || this.mimeType || 'audio/webm'

    this.mediaRecorder.ondataavailable = (event) => {
      if (event.data && event.data.size > 0) {
        this.chunks.push(event.data)
      }
    }

    this.setupAnalyser(this.stream)
    await this.requestWakeLock()

    this.segmentStartedAt = Date.now()
    this.mediaRecorder.start(250)
  }

  requestData(): void {
    const recorder = this.mediaRecorder
    if (recorder && recorder.state !== 'inactive' && typeof recorder.requestData === 'function') {
      try {
        recorder.requestData()
      } catch {
        // ignore if browser does not allow requestData in current state
      }
    }
  }

  pause(): boolean {
    const recorder = this.mediaRecorder
    if (!recorder || recorder.state !== 'recording' || typeof recorder.pause !== 'function') {
      return false
    }
    this.requestData()
    this.accumulatedMs += Math.max(0, Date.now() - this.segmentStartedAt)
    recorder.pause()
    return true
  }

  async ensureWakeLock(): Promise<void> {
    if (!this.wakeLock || this.wakeLock.released) {
      await this.requestWakeLock()
    }
  }

  resume(): boolean {
    const recorder = this.mediaRecorder
    if (!recorder || recorder.state !== 'paused' || typeof recorder.resume !== 'function') {
      return false
    }
    this.segmentStartedAt = Date.now()
    recorder.resume()
    return true
  }

  async stop(): Promise<RecordedAudio> {
    const recorder = this.mediaRecorder
    if (!recorder || recorder.state === 'inactive') {
      await this.cleanup()
      throw new Error('Запись не активна.')
    }

    const totalMs =
      recorder.state === 'paused'
        ? this.accumulatedMs
        : this.accumulatedMs + Math.max(0, Date.now() - this.segmentStartedAt)
    const durationSec = Math.max(1, Math.round(totalMs / 1000))

    const blob = await new Promise<Blob>((resolve, reject) => {
      recorder.onstop = () => {
        resolve(new Blob(this.chunks, { type: this.mimeType }))
      }
      recorder.onerror = () => {
        reject(new Error('Ошибка при завершении записи.'))
      }
      recorder.stop()
    })

    await this.cleanup()
    return { blob, mimeType: this.mimeType, durationSec }
  }

  async cancel(): Promise<void> {
    if (this.mediaRecorder && this.mediaRecorder.state !== 'inactive') {
      this.mediaRecorder.onstop = null
      this.mediaRecorder.stop()
    }
    await this.cleanup()
  }

  sampleLevels(barCount = 16): number[] {
    if (!this.analyser || this.isPaused) {
      return Array.from({ length: barCount }, () => 18)
    }

    const buffer = new Uint8Array(this.analyser.frequencyBinCount)
    this.analyser.getByteFrequencyData(buffer)

    const step = Math.max(1, Math.floor(buffer.length / barCount))
    const levels: number[] = []
    for (let i = 0; i < barCount; i++) {
      let sum = 0
      for (let j = 0; j < step; j++) {
        sum += buffer[i * step + j] ?? 0
      }
      const avg = sum / step
      levels.push(Math.min(100, Math.max(14, Math.round((avg / 255) * 100 * 1.4))))
    }
    return levels
  }

  private setupAnalyser(stream: MediaStream) {
    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
    if (!AudioCtx) return
    try {
      this.audioContext = new AudioCtx()
      const source = this.audioContext.createMediaStreamSource(stream)
      this.analyser = this.audioContext.createAnalyser()
      this.analyser.fftSize = 64
      source.connect(this.analyser)
    } catch {
      this.analyser = null
    }
  }

  private async requestWakeLock() {
    try {
      if ('wakeLock' in navigator) {
        this.wakeLock = await navigator.wakeLock.request('screen')
      }
    } catch {
      // WakeLock может быть недоступен на части браузеров или в фоне
    }
  }

  private async cleanup() {
    this.mediaRecorder = null
    this.chunks = []
    this.accumulatedMs = 0

    if (this.stream) {
      for (const track of this.stream.getTracks()) {
        track.stop()
      }
      this.stream = null
    }

    if (this.audioContext) {
      try {
        await this.audioContext.close()
      } catch {
        // ignore close error
      }
      this.audioContext = null
      this.analyser = null
    }

    if (this.wakeLock) {
      try {
        await this.wakeLock.release()
      } catch {
        // ignore release error
      }
      this.wakeLock = null
    }
  }
}
