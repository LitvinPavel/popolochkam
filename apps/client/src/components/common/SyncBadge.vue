<script setup lang="ts">
import { computed, shallowRef } from 'vue'
import { useRouter } from 'vue-router'
import { CheckCircle2, ChevronRight, CloudOff, CloudUpload, Loader2, RefreshCw, X, XCircle } from 'lucide-vue-next'
import type { Note, SyncHealth } from '@/types/note'
import { formatRecordedAt, resolveNoteKind, statusLabel } from '@/utils/formatters'

interface Props {
  health: SyncHealth
  pendingCount: number
  pendingNotes?: Note[]
  errorMessage?: string | null
  compact?: boolean
}

interface Emits {
  syncClick: []
}

const props = withDefaults(defineProps<Props>(), {
  pendingNotes: () => [],
  errorMessage: null,
  compact: false
})
const emit = defineEmits<Emits>()
const router = useRouter()

const isHovered = shallowRef(false)
const showMobileError = shallowRef(false)
const showQueuePopover = shallowRef(false)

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
  if (props.pendingNotes.length > 0) {
    showQueuePopover.value = !showQueuePopover.value
    showMobileError.value = false
    return
  }
  if (props.health === 'error' && props.compact && props.errorMessage) {
    showMobileError.value = !showMobileError.value
  } else {
    showMobileError.value = false
  }
  emit('syncClick')
}

function openPendingNote(note: Note) {
  showQueuePopover.value = false
  const routeName = resolveNoteKind(note) === 'task' ? 'task-detail' : 'note-detail'
  void router.push({ name: routeName, params: { id: note.id } })
}

function triggerManualSync() {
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
      :aria-expanded="pendingNotes.length > 0 ? showQueuePopover : undefined"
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
      v-if="showQueuePopover && pendingNotes.length > 0"
      class="sync-queue-popover"
      role="dialog"
      aria-label="Заметки в обработке"
    >
      <div class="sync-queue-head">
        <span class="sync-queue-title">В обработке ({{ pendingNotes.length }})</span>
        <div class="sync-queue-head-actions">
          <button
            type="button"
            class="sync-queue-refresh"
            title="Синхронизировать и обновить статусы"
            @click="triggerManualSync"
          >
            <RefreshCw :size="13" :class="{ 'spin-icon': health === 'syncing' }" />
            <span>Обновить</span>
          </button>
          <button
            type="button"
            class="sync-queue-close"
            aria-label="Закрыть"
            @click="showQueuePopover = false"
          >
            <X :size="14" />
          </button>
        </div>
      </div>

      <ul class="sync-queue-list">
        <li v-for="item in pendingNotes" :key="item.id">
          <button type="button" class="sync-queue-item" @click="openPendingNote(item)">
            <div class="sync-queue-item-body">
              <span class="sync-queue-item-title">{{ item.title || 'Без названия' }}</span>
              <span class="sync-queue-item-meta">
                <span class="sync-queue-status" :class="`sync-queue-status--${item.status}`">
                  {{ statusLabel(item.status) }}
                </span>
                <span>· {{ formatRecordedAt(item.recorded_at) }}</span>
              </span>
            </div>
            <ChevronRight :size="15" class="sync-queue-arrow" />
          </button>
        </li>
      </ul>
    </div>

    <div
      v-else-if="showMobileError && health === 'error' && errorMessage"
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

.sync-queue-popover {
  position: absolute;
  top: calc(100% + 8px);
  right: 0;
  z-index: 50;
  width: min(320px, calc(100vw - 24px));
  max-height: 360px;
  overflow-y: auto;
  border-radius: var(--radius-lg);
  border: 1px solid var(--border-strong);
  background: var(--bg-surface);
  box-shadow: var(--shadow-md, 0 10px 26px rgba(0, 0, 0, 0.2));
  display: flex;
  flex-direction: column;
}

.sync-queue-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 10px 12px;
  border-bottom: 1px solid var(--border-subtle);
}

.sync-queue-title {
  font-size: 0.82rem;
  font-weight: 700;
  color: var(--text-primary);
}

.sync-queue-head-actions {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.sync-queue-refresh {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 8px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface-muted);
  color: var(--text-primary);
  font-size: 0.74rem;
  font-weight: 600;
}

.sync-queue-close {
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  border: none;
  border-radius: var(--radius-full);
  background: transparent;
  color: var(--text-muted);
}

.sync-queue-list {
  list-style: none;
  margin: 0;
  padding: 6px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.sync-queue-item {
  width: 100%;
  text-align: left;
  padding: 8px 10px;
  border: none;
  border-radius: var(--radius-md);
  background: transparent;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.sync-queue-item:hover {
  background: var(--bg-surface-hover);
}

.sync-queue-item-body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.sync-queue-item-title {
  font-size: 0.84rem;
  font-weight: 600;
  color: var(--text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.sync-queue-item-meta {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 0.72rem;
  color: var(--text-muted);
}

.sync-queue-status {
  font-weight: 600;
  color: var(--status-warning);
}

.sync-queue-status--failed {
  color: var(--status-danger);
}

.sync-queue-arrow {
  flex-shrink: 0;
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
</style>
