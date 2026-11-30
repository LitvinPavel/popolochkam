import { onUnmounted, ref, shallowRef } from 'vue'
import { RecorderService, type RecordedAudio } from '@/services/audio/RecorderService'

export function useRecorder() {
  const service = new RecorderService()
  const isRecording = shallowRef(false)
  const isBusy = shallowRef(false)
  const elapsedSec = shallowRef(0)
  const errorMessage = shallowRef<string | null>(null)
  const bars = ref<number[]>(Array.from({ length: 16 }, () => 18))

  let timerId: number | null = null
  let waveId: number | null = null

  async function start(): Promise<void> {
    if (isRecording.value || isBusy.value) return
    errorMessage.value = null
    isBusy.value = true

    try {
      await service.start()
      isRecording.value = true
      elapsedSec.value = 0

      timerId = window.setInterval(() => {
        elapsedSec.value += 1
      }, 1000)

      waveId = window.setInterval(() => {
        bars.value = service.sampleLevels(16)
      }, 110)
    } catch (err) {
      errorMessage.value =
        err instanceof Error ? err.message : 'Не удалось начать запись.'
      stopIntervals()
    } finally {
      isBusy.value = false
    }
  }

  async function stop(): Promise<RecordedAudio | null> {
    if (!isRecording.value || isBusy.value) return null
    isBusy.value = true
    stopIntervals()

    try {
      const audio = await service.stop()
      isRecording.value = false
      elapsedSec.value = 0
      bars.value = Array.from({ length: 16 }, () => 18)
      return audio
    } catch (err) {
      errorMessage.value =
        err instanceof Error ? err.message : 'Не удалось сохранить запись.'
      isRecording.value = false
      return null
    } finally {
      isBusy.value = false
    }
  }

  async function cancel(): Promise<void> {
    stopIntervals()
    isRecording.value = false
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
    void cancel()
  })

  return {
    isRecording,
    isBusy,
    elapsedSec,
    errorMessage,
    bars,
    start,
    stop,
    cancel
  }
}
