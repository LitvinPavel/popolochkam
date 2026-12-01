<script setup lang="ts">
import { computed } from 'vue'
import { Mic, Square, X } from 'lucide-vue-next'
import { formatDuration } from '@/utils/formatters'

interface Props {
  isRecording: boolean
  elapsedSec: number
  bars: number[]
}

interface Emits {
  toggle: []
  cancel: []
}

const props = defineProps<Props>()
const emit = defineEmits<Emits>()

const formattedTime = computed(() => formatDuration(props.elapsedSec))
const hintText = computed(() =>
  props.isRecording
    ? 'Идёт запись — нажатие сохранит заметку'
    : 'Нажмите и надиктуйте мысль'
)
</script>

<template>
  <div class="recorder-stage">
    <div class="meter-zone" :class="{ 'meter-zone--active': isRecording }">
      <div class="timer" aria-live="polite">{{ formattedTime }}</div>
      <div class="waveform" aria-hidden="true">
        <span
          v-for="(height, idx) in bars"
          :key="idx"
          class="wave-bar"
          :style="{ height: isRecording ? `${height}%` : '18%' }"
        />
      </div>
    </div>

    <div class="button-row">
      <button
        v-if="isRecording"
        type="button"
        class="cancel-btn"
        aria-label="Отменить запись"
        title="Отменить запись"
        @click="emit('cancel')"
      >
        <X :size="22" />
      </button>

      <div class="record-ring-wrap">
        <span v-if="isRecording" class="pulse-ring" aria-hidden="true" />
        <button
          type="button"
          class="record-btn"
          :class="{ 'record-btn--active': isRecording }"
          :aria-label="isRecording ? 'Остановить и сохранить' : 'Начать запись'"
          @click="emit('toggle')"
        >
          <Square v-if="isRecording" :size="34" fill="currentColor" />
          <Mic v-else :size="42" />
        </button>
      </div>
    </div>

    <div class="recorder-hints">
      <p class="recorder-hint">{{ hintText }}</p>
      <p v-if="!isRecording" class="recorder-subhint">Работает и без сети</p>
    </div>
  </div>
</template>

<style scoped>
.recorder-stage {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 20px;
}

.meter-zone {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  opacity: 0.45;
  transition: opacity 0.2s ease;
}

.meter-zone--active {
  opacity: 1;
}

.timer {
  font-family: var(--font-mono);
  font-size: 2rem;
  font-weight: 600;
  letter-spacing: 0.04em;
  color: var(--text-primary);
}

.waveform {
  height: 36px;
  display: flex;
  align-items: center;
  gap: 5px;
}

.wave-bar {
  width: 4px;
  min-height: 6px;
  border-radius: var(--radius-full);
  background: var(--accent-record);
  transition: height 0.14s ease;
}

.button-row {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 148px;
}

.record-ring-wrap {
  position: relative;
  display: grid;
  place-items: center;
}

.pulse-ring {
  position: absolute;
  width: 144px;
  height: 144px;
  border-radius: var(--radius-full);
  background: var(--accent-record-glow);
  animation: pulse 1.6s ease-out infinite;
}

.record-btn {
  position: relative;
  z-index: 1;
  width: 124px;
  height: 124px;
  border-radius: var(--radius-full);
  border: 4px solid color-mix(in srgb, var(--bg-surface) 75%, transparent);
  background: var(--accent-record);
  color: #ffffff;
  display: grid;
  place-items: center;
  box-shadow: var(--shadow-record);
  transition: transform 0.16s ease, background-color 0.16s ease;
}

.record-btn:hover {
  background: var(--accent-record-hover);
  transform: scale(1.03);
}

.record-btn:active {
  transform: scale(0.96);
}

.record-btn--active {
  border-radius: 34px;
}

.cancel-btn {
  position: absolute;
  left: -76px;
  width: 48px;
  height: 48px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  display: grid;
  place-items: center;
  box-shadow: var(--shadow-sm);
}

.cancel-btn:hover {
  color: var(--status-danger);
  border-color: var(--status-danger);
}

.recorder-hints {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  text-align: center;
  max-width: 300px;
}

.recorder-hint {
  margin: 0;
  font-size: 0.94rem;
  font-weight: 500;
  color: var(--text-primary);
}

.recorder-subhint {
  margin: 0;
  font-size: 0.78rem;
  color: var(--text-muted);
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
