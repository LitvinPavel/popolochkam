<script setup lang="ts">
import { AlertCircle, CheckCircle2, Info, X } from 'lucide-vue-next'
import { useToast } from '@/composables/useToast'

const { toasts, dismissToast } = useToast()
</script>

<template>
  <div class="toast-stack" aria-live="polite" aria-atomic="true">
    <TransitionGroup name="toast">
      <div
        v-for="item in toasts"
        :key="item.id"
        class="toast-card"
        :class="`toast-card--${item.tone}`"
        role="status"
      >
        <CheckCircle2 v-if="item.tone === 'success'" :size="16" class="toast-icon" />
        <AlertCircle v-else-if="item.tone === 'error'" :size="16" class="toast-icon" />
        <Info v-else :size="16" class="toast-icon" />
        <span class="toast-msg">{{ item.message }}</span>
        <button
          type="button"
          class="toast-close"
          aria-label="Закрыть уведомление"
          @click="dismissToast(item.id)"
        >
          <X :size="14" />
        </button>
      </div>
    </TransitionGroup>
  </div>
</template>

<style scoped>
.toast-stack {
  position: fixed;
  right: 16px;
  bottom: calc(80px + var(--safe-bottom));
  z-index: 60;
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-width: min(360px, calc(100vw - 32px));
  pointer-events: none;
}

.toast-card {
  pointer-events: auto;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 14px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-strong);
  background: var(--bg-surface);
  color: var(--text-primary);
  box-shadow: var(--shadow-md);
  font-size: 0.875rem;
  font-weight: 500;
}

.toast-card--success {
  border-color: color-mix(in srgb, var(--status-success) 45%, transparent);
}

.toast-card--success .toast-icon {
  color: var(--status-success);
}

.toast-card--error {
  border-color: color-mix(in srgb, var(--status-danger) 45%, transparent);
}

.toast-card--error .toast-icon {
  color: var(--status-danger);
}

.toast-card--info .toast-icon {
  color: var(--accent-primary-text);
}

.toast-icon {
  flex-shrink: 0;
}

.toast-msg {
  flex: 1;
  line-height: 1.35;
}

.toast-close {
  flex-shrink: 0;
  border: none;
  background: transparent;
  color: var(--text-muted);
  display: grid;
  place-items: center;
  padding: 2px;
}

.toast-enter-active,
.toast-leave-active {
  transition: all 0.2s ease;
}

.toast-enter-from,
.toast-leave-to {
  opacity: 0;
  transform: translateY(8px);
}

@media (min-width: 820px) {
  .toast-stack {
    bottom: 24px;
    right: 24px;
  }
}
</style>
