<script setup lang="ts">
import { computed, onUnmounted, shallowRef, watch } from 'vue'
import { Loader2, Mic, Pause, Play, Square, X } from 'lucide-vue-next'
import { formatDuration } from '@/utils/formatters'

interface Props {
  isRecording: boolean
  isPaused?: boolean
  isProcessing?: boolean
  processingLabel?: string | null
  elapsedSec: number
  bars: number[]
}

interface Emits {
  toggle: []
  togglePause: []
  cancel: []
}

const props = withDefaults(defineProps<Props>(), {
  isPaused: false,
  isProcessing: false,
  processingLabel: null
})
const emit = defineEmits<Emits>()

const confirmCancel = shallowRef(false)
let confirmTimer: ReturnType<typeof setTimeout> | null = null

function clearConfirm() {
  confirmCancel.value = false
  if (confirmTimer !== null) {
    clearTimeout(confirmTimer)
    confirmTimer = null
  }
}

watch(
  () => props.isRecording,
  (recording) => {
    if (!recording) clearConfirm()
  }
)

onUnmounted(() => {
  clearConfirm()
})

function handleCancelClick() {
  if (props.elapsedSec <= 3 || confirmCancel.value) {
    clearConfirm()
    emit('cancel')
    return
  }
  confirmCancel.value = true
  confirmTimer = setTimeout(() => {
    confirmCancel.value = false
    confirmTimer = null
  }, 3500)
}

const formattedTime = computed(() => formatDuration(props.elapsedSec))

const statusBadge = computed(() => {
  if (props.isProcessing) {
    return { tone: 'processing', label: props.processingLabel || 'Сохраняем и обрабатываем…' }
  }
  if (props.isRecording && props.isPaused) {
    return { tone: 'paused', label: 'На паузе' }
  }
  if (props.isRecording) {
    return { tone: 'recording', label: 'Идёт запись' }
  }
  return null
})

const hintText = computed(() => {
  if (props.isProcessing) return 'Аудио сохранено и отправлено в обработку'
  if (props.isRecording && props.isPaused) {
    return 'Нажмите ▶ чтобы продолжить, или центральную кнопку для сохранения'
  }
  if (props.isRecording) return 'Нажмите по центру, чтобы сохранить заметку'
  return 'Нажмите и надиктуйте мысль'
})
</script>

<template>
  <div class="recorder-stage">
    <div
      class="meter-zone"
      :class="{
        'meter-zone--active': isRecording && !isPaused,
        'meter-zone--paused': isRecording && isPaused
      }"
    >
      <div v-if="statusBadge" class="state-pill" :class="`state-pill--${statusBadge.tone}`">
        <Loader2 v-if="statusBadge.tone === 'processing'" :size="12" class="spin-icon" />
        <span v-else class="state-dot" aria-hidden="true" />
        <span>{{ statusBadge.label }}</span>
      </div>

      <div class="timer" aria-live="polite">{{ formattedTime }}</div>
      <div class="waveform" aria-hidden="true">
        <span
          v-for="(height, idx) in bars"
          :key="idx"
          class="wave-bar"
          :style="{ height: isRecording && !isPaused ? `${height}%` : '18%' }"
        />
      </div>
    </div>

    <div class="button-row">
      <button
        v-if="isRecording"
        type="button"
        class="side-btn"
        :class="{ 'side-btn--resume': isPaused }"
        :aria-label="isPaused ? 'Продолжить запись' : 'Поставить на паузу'"
        :title="isPaused ? 'Продолжить запись' : 'Пауза'"
        @click="emit('togglePause')"
      >
        <Play v-if="isPaused" :size="20" fill="currentColor" />
        <Pause v-else :size="20" />
      </button>

      <div class="record-ring-wrap">
        <span v-if="isRecording && !isPaused" class="pulse-ring" aria-hidden="true" />
        <button
          type="button"
          class="record-btn"
          :class="{
            'record-btn--active': isRecording,
            'record-btn--paused': isRecording && isPaused,
            'record-btn--processing': isProcessing
          }"
          :disabled="isProcessing"
          :aria-label="
            isProcessing
              ? 'Сохранение заметки'
              : isRecording
                ? 'Остановить и сохранить'
                : 'Начать запись'
          "
          @click="emit('toggle')"
        >
          <Loader2 v-if="isProcessing" :size="36" class="spin-icon" />
          <Square v-else-if="isRecording" :size="30" fill="currentColor" />
          <Mic v-else :size="38" />
        </button>
      </div>

      <button
        v-if="isRecording"
        type="button"
        class="side-btn side-btn--cancel"
        :class="{ 'side-btn--confirm': confirmCancel }"
        :aria-label="confirmCancel ? 'Подтвердить отмену записи' : 'Отменить запись'"
        :title="confirmCancel ? 'Нажмите ещё раз для отмены' : 'Отменить запись'"
        @click="handleCancelClick"
      >
        <X :size="20" />
        <span v-if="confirmCancel" class="confirm-tag">Точно?</span>
      </button>
    </div>

    <div class="recorder-hints">
      <p class="recorder-hint">{{ hintText }}</p>
      <p v-if="!isRecording && !isProcessing" class="recorder-subhint">Работает и без сети</p>
    </div>
  </div>
</template>

<style scoped>
.recorder-stage {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
}

.meter-zone {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  opacity: 0.45;
  transition: opacity 0.2s ease;
}

.meter-zone--active,
.meter-zone--paused {
  opacity: 1;
}

.state-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 10px;
  border-radius: var(--radius-full);
  font-size: 0.76rem;
  font-weight: 600;
}

.state-pill--recording {
  background: color-mix(in srgb, var(--accent-record) 14%, transparent);
  color: var(--accent-record);
}

.state-pill--paused {
  background: var(--status-warning-soft);
  color: var(--status-warning);
}

.state-pill--processing {
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
}

.state-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: currentColor;
}

.timer {
  font-family: var(--font-mono);
  font-size: 1.75rem;
  font-weight: 600;
  letter-spacing: 0.04em;
  color: var(--text-primary);
  line-height: 1.15;
}

.waveform {
  height: 28px;
  display: flex;
  align-items: center;
  gap: 4px;
}

.wave-bar {
  width: 4px;
  min-height: 5px;
  border-radius: var(--radius-full);
  background: var(--accent-record);
  transition: height 0.14s ease;
}

.meter-zone--paused .wave-bar {
  background: var(--text-muted);
}

.button-row {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 20px;
  min-height: 122px;
}

.record-ring-wrap {
  position: relative;
  display: grid;
  place-items: center;
}

.pulse-ring {
  position: absolute;
  width: 128px;
  height: 128px;
  border-radius: var(--radius-full);
  background: var(--accent-record-glow);
  animation: pulse 1.6s ease-out infinite;
}

.record-btn {
  position: relative;
  z-index: 1;
  width: 108px;
  height: 108px;
  border-radius: var(--radius-full);
  border: 4px solid color-mix(in srgb, var(--bg-surface) 75%, transparent);
  background: var(--accent-record);
  color: #ffffff;
  display: grid;
  place-items: center;
  box-shadow: var(--shadow-record);
  transition: transform 0.16s ease, background-color 0.16s ease, border-radius 0.16s ease;
}

.record-btn:hover:not(:disabled) {
  background: var(--accent-record-hover);
  transform: scale(1.03);
}

.record-btn:active:not(:disabled) {
  transform: scale(0.96);
}

.record-btn--active {
  border-radius: 30px;
}

.record-btn--paused {
  background: var(--status-success);
  box-shadow: 0 10px 28px rgba(5, 150, 105, 0.28);
}

.record-btn--processing {
  background: var(--accent-primary);
  box-shadow: 0 10px 28px rgba(2, 132, 199, 0.25);
  cursor: wait;
}

.side-btn {
  position: relative;
  width: 48px;
  height: 48px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  display: grid;
  place-items: center;
  box-shadow: var(--shadow-sm);
  transition: border-color 0.15s ease, color 0.15s ease, background-color 0.15s ease;
}

.side-btn:hover {
  border-color: var(--border-strong);
  color: var(--text-primary);
}

.side-btn--resume {
  border-color: var(--accent-primary);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
}

.side-btn--cancel:hover {
  color: var(--status-danger);
  border-color: var(--status-danger);
}

.side-btn--confirm {
  border-color: var(--status-danger);
  background: var(--status-danger);
  color: #fff;
}

.side-btn--confirm:hover {
  color: #fff;
}

.confirm-tag {
  position: absolute;
  top: calc(100% + 5px);
  left: 50%;
  transform: translateX(-50%);
  white-space: nowrap;
  font-size: 0.72rem;
  font-weight: 600;
  color: var(--status-danger);
}

.recorder-hints {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
  text-align: center;
  max-width: 300px;
}

.recorder-hint {
  margin: 0;
  font-size: 0.9rem;
  font-weight: 500;
  color: var(--text-primary);
}

.recorder-subhint {
  margin: 0;
  font-size: 0.76rem;
  color: var(--text-muted);
}

.spin-icon {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

@keyframes pulse {
  0% {
    transform: scale(0.92);
    opacity: 0.9;
  }
  100% {
    transform: scale(1.32);
    opacity: 0;
  }
}
</style>
