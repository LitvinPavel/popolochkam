import { onUnmounted, ref, shallowRef } from 'vue'
import { RecorderService, type RecordedAudio } from '@/services/audio/RecorderService'

export function useRecorder() {
  const service = new RecorderService()
  const isRecording = shallowRef(false)
  const isPaused = shallowRef(false)
  const isBusy = shallowRef(false)
  const elapsedSec = shallowRef(0)
  const errorMessage = shallowRef<string | null>(null)
  const bars = ref<number[]>(Array.from({ length: 16 }, () => 18))

  function handleVisibilityChange() {
    if (typeof document === 'undefined' || !isRecording.value) return
    if (document.visibilityState === 'hidden') {
      service.requestData()
      if (!isPaused.value) {
        pause()
      }
    } else if (document.visibilityState === 'visible') {
      void service.ensureWakeLock()
    }
  }

  if (typeof document !== 'undefined') {
    document.addEventListener('visibilitychange', handleVisibilityChange)
  }

  let timerId: number | null = null
  let waveId: number | null = null

  function startIntervals() {
    stopIntervals()
    timerId = window.setInterval(() => {
      elapsedSec.value += 1
    }, 1000)

    waveId = window.setInterval(() => {
      bars.value = service.sampleLevels(16)
    }, 110)
  }

  async function start(): Promise<void> {
    if (isRecording.value || isBusy.value) return
    errorMessage.value = null
    isBusy.value = true

    try {
      await service.start()
      isRecording.value = true
      isPaused.value = false
      elapsedSec.value = 0
      startIntervals()
    } catch (err) {
      errorMessage.value =
        err instanceof Error ? err.message : 'Не удалось начать запись.'
      stopIntervals()
    } finally {
      isBusy.value = false
    }
  }

  function pause(): void {
    if (!isRecording.value || isPaused.value || isBusy.value) return
    if (service.pause()) {
      isPaused.value = true
      stopIntervals()
      bars.value = Array.from({ length: 16 }, () => 18)
    }
  }

  function resume(): void {
    if (!isRecording.value || !isPaused.value || isBusy.value) return
    if (service.resume()) {
      isPaused.value = false
      startIntervals()
    }
  }

  function togglePause(): void {
    if (isPaused.value) {
      resume()
    } else {
      pause()
    }
  }

  async function stop(): Promise<RecordedAudio | null> {
    if (!isRecording.value || isBusy.value) return null
    isBusy.value = true
    stopIntervals()

    try {
      const audio = await service.stop()
      isRecording.value = false
      isPaused.value = false
      elapsedSec.value = 0
      bars.value = Array.from({ length: 16 }, () => 18)
      return audio
    } catch (err) {
      errorMessage.value =
        err instanceof Error ? err.message : 'Не удалось сохранить запись.'
      isRecording.value = false
      isPaused.value = false
      return null
    } finally {
      isBusy.value = false
    }
  }

  async function cancel(): Promise<void> {
    stopIntervals()
    isRecording.value = false
    isPaused.value = false
    elapsedSec.value = 0
    bars.value = Array.from({ length: 16 }, () => 18)
    await service.cancel()
  }

  function stopIntervals() {
    if (timerId !== null) {
      clearInterval(timerId)
      timerId = null
    }
    if (waveId !== null) {
      clearInterval(waveId)
      waveId = null
    }
  }

  onUnmounted(() => {
    if (typeof document !== 'undefined') {
      document.removeEventListener('visibilitychange', handleVisibilityChange)
    }
    void cancel()
  })

  return {
    isRecording,
    isPaused,
    isBusy,
    elapsedSec,
    errorMessage,
    bars,
    start,
    pause,
    resume,
    togglePause,
    stop,
    cancel
  }
}
