<script setup lang="ts">
import { shallowRef } from 'vue'
import { Loader2, Send } from 'lucide-vue-next'

interface Props {
  disabled?: boolean
}

interface Emits {
  submit: [text: string]
}

const props = withDefaults(defineProps<Props>(), {
  disabled: false
})
const emit = defineEmits<Emits>()

const draft = shallowRef('')

function handleSend() {
  const value = draft.value.trim()
  if (!value || props.disabled) return
  emit('submit', value)
  draft.value = ''
}
</script>

<template>
  <div class="quick-text-wrap">
    <form class="text-form" @submit.prevent="handleSend">
      <textarea
        v-model="draft"
        class="text-input"
        rows="5"
        :disabled="disabled"
        placeholder="Текст заметки, задачи или идеи…"
        autofocus
        @keydown.meta.enter.prevent="handleSend"
        @keydown.ctrl.enter.prevent="handleSend"
      />
      <div class="form-footer">
        <span class="offline-note">Работает и без сети</span>
        <button
          type="submit"
          class="btn-send"
          :disabled="disabled || !draft.trim()"
        >
          <Loader2 v-if="disabled" :size="15" class="spin-icon" />
          <Send v-else :size="15" />
          <span>{{ disabled ? 'Сохранение…' : 'Сохранить' }}</span>
        </button>
      </div>
    </form>
  </div>
</template>

<style scoped>
.quick-text-wrap {
  width: 100%;
  max-width: 480px;
  display: flex;
  justify-content: center;
}

.text-form {
  width: 100%;
  padding: 14px;
  border-radius: var(--radius-lg);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.text-input {
  width: 100%;
  resize: vertical;
  border: none;
  background: transparent;
  color: var(--text-primary);
  font-size: 0.96rem;
  line-height: 1.5;
  outline: none;
}

.form-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.offline-note {
  font-size: 0.78rem;
  color: var(--text-muted);
}

.btn-send {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 8px 16px;
  border-radius: var(--radius-sm);
  border: none;
  background: var(--accent-primary);
  color: var(--text-on-accent);
  font-size: 0.875rem;
  font-weight: 600;
}

.btn-send:disabled {
  background: var(--bg-surface-muted);
  color: var(--text-muted);
  cursor: not-allowed;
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
