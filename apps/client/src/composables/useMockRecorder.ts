import { onUnmounted, ref, shallowRef } from 'vue'

export function useMockRecorder() {
  const isRecording = shallowRef(false)
  const elapsedSec = shallowRef(0)
  const bars = ref<number[]>(Array.from({ length: 16 }, () => 18))

  let timerId: number | null = null
  let waveId: number | null = null

  function start() {
    if (isRecording.value) return
    isRecording.value = true
    elapsedSec.value = 0

    timerId = window.setInterval(() => {
      elapsedSec.value += 1
    }, 1000)

    waveId = window.setInterval(() => {
      bars.value = bars.value.map(() => Math.round(16 + Math.random() * 78))
    }, 140)
  }

  function stop(): number {
    const duration = elapsedSec.value
    cleanup()
    return Math.max(1, duration)
  }

  function cancel() {
    cleanup()
  }

  function cleanup() {
    isRecording.value = false
    if (timerId !== null) {
      clearInterval(timerId)
      timerId = null
    }
    if (waveId !== null) {
      clearInterval(waveId)
      waveId = null
    }
    elapsedSec.value = 0
    bars.value = Array.from({ length: 16 }, () => 18)
  }

  onUnmounted(cleanup)

  return {
    isRecording,
    elapsedSec,
    bars,
    start,
    stop,
    cancel
  }
}
