<script setup lang="ts">
import { computed } from 'vue'
import { CheckCircle2, CloudOff, CloudUpload, Loader2 } from 'lucide-vue-next'
import type { SyncHealth } from '@/types/note'

interface Props {
  health: SyncHealth
  pendingCount: number
  lastError?: string | null
}

interface Emits {
  syncClick: []
}

const props = defineProps<Props>()
const emit = defineEmits<Emits>()

const label = computed(() => {
  switch (props.health) {
    case 'offline':
      return props.pendingCount > 0 ? `Офлайн · ${props.pendingCount}` : 'Офлайн'
    case 'syncing':
      return 'Синхронизация…'
    case 'pending':
      return `В очереди: ${props.pendingCount}`
    case 'synced':
      return 'Всё по полочкам'
  }
})

const tooltip = computed(() => {
  if (props.lastError && props.health !== 'synced') {
    return `${props.lastError} — нажмите для повтора`
  }
  return props.health === 'pending' ? 'Отправить очередь сейчас' : label.value
})

const badgeClass = computed(() => ['sync-badge', `sync-badge--${props.health}`])
</script>

<template>
  <button
    type="button"
    :class="badgeClass"
    :title="tooltip"
    @click="emit('syncClick')"
  >
    <CloudOff v-if="health === 'offline'" :size="15" />
    <Loader2 v-else-if="health === 'syncing'" :size="15" class="spin-icon" />
    <CloudUpload v-else-if="health === 'pending'" :size="15" />
    <CheckCircle2 v-else :size="15" />
    <span class="sync-label">{{ label }}</span>
  </button>
</template>

<style scoped>
.sync-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 11px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  font-size: 0.8125rem;
  font-weight: 500;
  white-space: nowrap;
  transition: background-color 0.15s ease, border-color 0.15s ease;
}

.sync-badge--synced {
  color: var(--status-success);
  background: var(--status-success-soft);
  border-color: transparent;
}

.sync-badge--pending,
.sync-badge--syncing {
  color: var(--status-warning);
  background: var(--status-warning-soft);
  border-color: transparent;
}

.sync-badge--offline {
  color: var(--text-secondary);
  background: var(--bg-surface-muted);
}

.sync-label {
  line-height: 1;
}

@media (max-width: 520px) {
  .sync-badge--synced {
    padding: 6px 8px;
  }

  .sync-badge--synced .sync-label {
    display: none;
  }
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
