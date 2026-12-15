<script setup lang="ts">
import { computed, shallowRef } from 'vue'
import { CheckCircle2, CloudOff, CloudUpload, Loader2, RefreshCw, XCircle } from 'lucide-vue-next'
import type { SyncHealth } from '@/types/note'

interface Props {
  health: SyncHealth
  pendingCount: number
  errorMessage?: string | null
  compact?: boolean
}

interface Emits {
  syncClick: []
}

const props = withDefaults(defineProps<Props>(), {
  errorMessage: null,
  compact: false
})
const emit = defineEmits<Emits>()

const isHovered = shallowRef(false)
const showMobileError = shallowRef(false)

const label = computed(() => {
  switch (props.health) {
    case 'offline':
      return props.pendingCount > 0 ? `Офлайн · ${props.pendingCount}` : 'Офлайн'
    case 'syncing':
      return 'Синхронизация…'
    case 'error':
      return props.errorMessage ? `Ошибка: ${props.errorMessage}` : 'Ошибка синхронизации'
    case 'pending':
      return `В обработке: ${props.pendingCount}`
    case 'synced':
      return isHovered.value ? 'Обновить' : 'Всё по полочкам'
  }
})

const tooltip = computed(() => {
  if (props.health === 'error') {
    return props.errorMessage
      ? `Ошибка синхронизации: ${props.errorMessage}. Нажатие повторит отправку.`
      : 'Ошибка синхронизации. Нажатие повторит отправку.'
  }
  if (props.health === 'synced') return 'Обновить и синхронизировать заметки'
  if (props.health === 'pending') return `В обработке: ${props.pendingCount}. Нажатие обновит статусы.`
  return label.value
})

const badgeClass = computed(() => [
  'sync-badge',
  `sync-badge--${props.health}`,
  { 'sync-badge--compact': props.compact }
])

function handleClick() {
  if (props.health === 'error' && props.compact && props.errorMessage) {
    showMobileError.value = !showMobileError.value
  } else {
    showMobileError.value = false
  }
  emit('syncClick')
}
</script>

<template>
  <div class="sync-badge-wrap">
    <button
      type="button"
      :class="badgeClass"
      :title="tooltip"
      :aria-label="tooltip"
      :disabled="health === 'syncing'"
      @mouseenter="isHovered = true"
      @mouseleave="isHovered = false"
      @click="handleClick"
    >
      <CloudOff v-if="health === 'offline'" :size="16" />
      <Loader2 v-else-if="health === 'syncing'" :size="16" class="spin-icon" />
      <XCircle v-else-if="health === 'error'" :size="16" />
      <CloudUpload v-else-if="health === 'pending'" :size="16" />
      <RefreshCw v-else-if="isHovered" :size="16" />
      <CheckCircle2 v-else :size="16" />
      <span v-if="!compact" class="sync-label">{{ label }}</span>
    </button>

    <div
      v-if="showMobileError && health === 'error' && errorMessage"
      class="sync-error-popover"
      role="status"
      @click="showMobileError = false"
    >
      {{ errorMessage }}
    </div>
  </div>
</template>

<style scoped>
.sync-badge-wrap {
  position: relative;
  display: inline-flex;
  align-items: center;
}

.sync-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  height: 34px;
  padding: 0 12px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  font-size: 0.8125rem;
  font-weight: 500;
  white-space: nowrap;
  transition: background-color 0.15s ease, color 0.15s ease, border-color 0.15s ease;
}

.sync-badge--compact {
  width: 34px;
  padding: 0;
}

.sync-badge--synced {
  color: var(--status-success);
  background: var(--status-success-soft);
  border-color: transparent;
}

.sync-badge--synced:hover:not(:disabled) {
  background: color-mix(in srgb, var(--status-success) 18%, transparent);
}

.sync-badge--pending,
.sync-badge--syncing {
  color: var(--status-warning);
  background: var(--status-warning-soft);
  border-color: transparent;
}

.sync-badge--error {
  color: var(--status-danger);
  background: var(--status-danger-soft);
  border-color: color-mix(in srgb, var(--status-danger) 35%, transparent);
}

.sync-badge--offline {
  color: var(--text-secondary);
  background: var(--bg-surface-muted);
}

.sync-badge:disabled {
  cursor: wait;
}

.sync-label {
  line-height: 1;
  max-width: 280px;
  overflow: hidden;
  text-overflow: ellipsis;
}

.sync-error-popover {
  position: absolute;
  top: calc(100% + 8px);
  right: 0;
  z-index: 40;
  width: max-content;
  max-width: 240px;
  padding: 8px 10px;
  border-radius: var(--radius-md);
  background: var(--bg-surface);
  border: 1px solid color-mix(in srgb, var(--status-danger) 45%, transparent);
  color: var(--status-danger);
  font-size: 0.78rem;
  line-height: 1.35;
  box-shadow: var(--shadow-md, 0 8px 20px rgba(0, 0, 0, 0.14));
}

.spin-icon {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}
</style>
