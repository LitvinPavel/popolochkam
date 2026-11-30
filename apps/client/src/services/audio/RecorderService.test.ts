// Additional tests for RecorderService start/stop and sampleLevels
import { vi, describe, it, expect, beforeAll, afterAll } from 'vitest'
import { RecorderService } from './RecorderService'

// Mock implementations
const mockTrack = { stop: vi.fn() }
const mockStream = {
  getTracks: vi.fn(() => [mockTrack]),
  getAudioTracks: vi.fn(() => []),
}

class MockMediaRecorder {
  static isTypeSupported = vi.fn((mime: string) => mime === 'audio/webm;codecs=opus')
  mimeType: string
  state = 'inactive'
  ondataavailable: ((e: any) => void) | null = null
  onstop: (() => void) | null = null
  onerror: ((e: any) => void) | null = null
  constructor(public stream: any, public options: any) {
    this.mimeType = options.mimeType || ''
  }
  start() {
    this.state = 'recording'
    // simulate data after a short delay
    setTimeout(() => {
      if (this.ondataavailable) this.ondataavailable({ data: new Blob(['test'], { type: this.mimeType }) })
    }, 10)
  }
  stop() {
    this.state = 'inactive'
    if (this.onstop) this.onstop()
  }
}

beforeAll(() => {
  // Mock getUserMedia
  // @ts-ignore
  global.navigator.mediaDevices = { getUserMedia: vi.fn(() => Promise.resolve(mockStream)) }
  // Mock MediaRecorder
  // @ts-ignore
  global.MediaRecorder = MockMediaRecorder as any
  // Mock window.AudioContext for analyser
  // @ts-ignore
  (global as any).window = { AudioContext: class {} }
})

afterAll(() => {
  // @ts-ignore
  delete (global as any).navigator.mediaDevices
  // @ts-ignore
  delete (global as any).MediaRecorder
})

describe('RecorderService start/stop flow', () => {
  it('records audio and returns blob with correct mime and duration', async () => {
    const service = new RecorderService()
    await service.start()
    const result = await service.stop()
    expect(result.mimeType).toBe('audio/webm;codecs=opus')
    expect(result.blob).toBeInstanceOf(Blob)
    expect(result.durationSec).toBeGreaterThanOrEqual(1)
  })
})

describe('RecorderService sampleLevels fallback', () => {
  it('returns default levels when analyser is not set', () => {
    const service = new RecorderService()
    // Force analyser to null by not calling start()
    const levels = service.sampleLevels(4)
    expect(levels).toEqual([18, 18, 18, 18])
  })
})
