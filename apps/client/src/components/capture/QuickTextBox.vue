<script setup lang="ts">
import { shallowRef } from 'vue'
import { Keyboard, Send } from 'lucide-vue-next'

interface Emits {
  submit: [text: string]
}

const emit = defineEmits<Emits>()

const isOpen = shallowRef(false)
const draft = shallowRef('')

function handleSend() {
  const value = draft.value.trim()
  if (!value) return
  emit('submit', value)
  draft.value = ''
  isOpen.value = false
}
</script>

<template>
  <div class="quick-text-wrap">
    <button
      v-if="!isOpen"
      type="button"
      class="toggle-text-btn"
      @click="isOpen = true"
    >
      <Keyboard :size="16" />
      <span>Или записать текстом (метро / встреча)</span>
    </button>

    <form v-else class="text-form" @submit.prevent="handleSend">
      <textarea
        v-model="draft"
        class="text-input"
        rows="3"
        placeholder="Напишите мысль или вопрос для AI…"
        autofocus
        @keydown.meta.enter.prevent="handleSend"
        @keydown.ctrl.enter.prevent="handleSend"
      />
      <div class="form-actions">
        <button
          type="button"
          class="btn-ghost"
          @click="isOpen = false"
        >
          Скрыть
        </button>
        <button
          type="submit"
          class="btn-send"
          :disabled="!draft.trim()"
        >
          <Send :size="15" />
          <span>Сохранить</span>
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

.toggle-text-btn {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 9px 16px;
  border-radius: var(--radius-full);
  border: 1px dashed var(--border-strong);
  background: transparent;
  color: var(--text-secondary);
  font-size: 0.875rem;
}

.toggle-text-btn:hover {
  background: var(--bg-surface);
  color: var(--text-primary);
}

.text-form {
  width: 100%;
  padding: 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.text-input {
  width: 100%;
  resize: vertical;
  border: none;
  background: transparent;
  font-size: 0.95rem;
  line-height: 1.45;
  outline: none;
}

.form-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

.btn-ghost {
  padding: 7px 12px;
  border-radius: var(--radius-sm);
  border: none;
  background: transparent;
  color: var(--text-secondary);
  font-size: 0.85rem;
}

.btn-send {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 14px;
  border-radius: var(--radius-sm);
  border: none;
  background: var(--text-primary);
  color: var(--bg-canvas);
  font-size: 0.85rem;
  font-weight: 500;
}

.btn-send:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
</style>
