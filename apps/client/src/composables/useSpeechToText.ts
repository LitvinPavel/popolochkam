import { computed, onBeforeUnmount, shallowRef } from 'vue'
import {
  SpeechService,
  type SpeechSessionState,
  type SpeechStartOptions
} from '@/services/speech/SpeechService'

export function useSpeechToText(defaultOptions: SpeechStartOptions = { lang: 'ru-RU', interimResults: true }) {
  const service = new SpeechService()
  const state = shallowRef<SpeechSessionState>('idle')
  const finalText = shallowRef('')
  const interimText = shallowRef('')
  const transcript = shallowRef('')
  const errorMessage = shallowRef<string | null>(null)
  const elapsedSec = shallowRef(0)

  let timer: number | null = null

  const isListening = computed(
    () => state.value === 'starting' || state.value === 'listening'
  )
  const isSupported = computed(() => service.isSupported())

  function clearTimer() {
    if (timer !== null) {
      window.clearInterval(timer)
      timer = null
    }
  }

  function startTimer() {
    clearTimer()
    elapsedSec.value = 0
    timer = window.setInterval(() => {
      elapsedSec.value += 1
    }, 1000)
  }

  function reset() {
    finalText.value = ''
    interimText.value = ''
    transcript.value = ''
    errorMessage.value = null
    elapsedSec.value = 0
  }

  async function start(options: SpeechStartOptions = {}): Promise<boolean> {
    errorMessage.value = null
    finalText.value = ''
    interimText.value = ''
    transcript.value = ''
    startTimer()
    try {
      await service.start(
        { ...defaultOptions, ...options },
        {
          onTranscript(ev) {
            finalText.value = ev.finalText
            interimText.value = ev.interimText
            transcript.value = ev.transcript
          },
          onStateChange(next) {
            state.value = next
            if (next === 'idle' || next === 'error') {
              clearTimer()
            }
          },
          onError(msg) {
            errorMessage.value = msg
            clearTimer()
          }
        }
      )
      return true
    } catch (err) {
      clearTimer()
      if (!errorMessage.value) {
        errorMessage.value =
          err instanceof Error ? err.message : 'Не удалось запустить распознавание речи.'
      }
      state.value = 'error'
      return false
    }
  }

  async function stop(): Promise<string> {
    clearTimer()
    const result = await service.stop()
    const finalResult = (result || transcript.value || '').trim()
    transcript.value = finalResult
    finalText.value = finalResult
    interimText.value = ''
    return finalResult
  }

  async function cancel(): Promise<void> {
    clearTimer()
    await service.cancel()
    reset()
  }

  onBeforeUnmount(() => {
    clearTimer()
    if (isListening.value) {
      void service.cancel()
    }
  })

  return {
    mode: service.mode,
    state,
    isSupported,
    isListening,
    finalText,
    interimText,
    transcript,
    elapsedSec,
    errorMessage,
    start,
    stop,
    cancel,
    reset
  }
}
