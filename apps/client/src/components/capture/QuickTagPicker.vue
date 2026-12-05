<script setup lang="ts">
import { nextTick, shallowRef } from 'vue'
import { Check, Hash, Plus, X } from 'lucide-vue-next'

interface Props {
  tags: string[]
  selectedTag: string | null
  disabled?: boolean
}

interface Emits {
  select: [tag: string | null]
  addTag: [tag: string]
}

const props = withDefaults(defineProps<Props>(), {
  disabled: false
})
const emit = defineEmits<Emits>()

const isAdding = shallowRef(false)
const customTagInput = shallowRef('')
const inputRef = shallowRef<HTMLInputElement | null>(null)

function toggleTag(tag: string) {
  if (props.disabled) return
  emit('select', props.selectedTag === tag ? null : tag)
}

async function openAddInput() {
  if (props.disabled) return
  isAdding.value = true
  await nextTick()
  inputRef.value?.focus()
}

function cancelAdd() {
  isAdding.value = false
  customTagInput.value = ''
}

function submitCustomTag() {
  const cleaned = customTagInput.value.trim().replace(/^#/, '').toLowerCase()
  if (!cleaned) {
    cancelAdd()
    return
  }
  emit('addTag', cleaned)
  emit('select', cleaned)
  cancelAdd()
}
</script>

<template>
  <div class="tag-picker" role="group" aria-label="Быстрый тег">
    <button
      v-for="tag in tags"
      :key="tag"
      type="button"
      class="tag-chip"
      :class="{ 'tag-chip--active': selectedTag === tag }"
      :disabled="disabled"
      @click="toggleTag(tag)"
    >
      <Hash :size="13" />
      <span>{{ tag }}</span>
    </button>

    <form v-if="isAdding" class="add-tag-form" @submit.prevent="submitCustomTag">
      <input
        ref="inputRef"
        v-model="customTagInput"
        type="text"
        class="add-tag-input"
        placeholder="Новый тег"
        maxlength="32"
        @keydown.esc.prevent="cancelAdd"
      />
      <button type="submit" class="add-tag-action" title="Добавить тег" aria-label="Добавить тег">
        <Check :size="14" />
      </button>
      <button
        type="button"
        class="add-tag-action"
        title="Отмена"
        aria-label="Отмена"
        @click="cancelAdd"
      >
        <X :size="14" />
      </button>
    </form>

    <button
      v-else
      type="button"
      class="tag-chip tag-chip--add"
      :disabled="disabled"
      title="Добавить свой тег"
      @click="openAddInput"
    >
      <Plus :size="14" />
      <span>Тег</span>
    </button>
  </div>
</template>

<style scoped>
.tag-picker {
  width: 100%;
  max-width: 100%;
  display: flex;
  flex-wrap: nowrap;
  align-items: center;
  gap: 8px;
  overflow-x: auto;
  padding: 2px 4px;
  scrollbar-width: none;
}

.tag-picker::-webkit-scrollbar {
  display: none;
}

.tag-chip {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 6px 12px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 0.84rem;
  font-weight: 500;
  white-space: nowrap;
  transition: all 0.15s ease;
}

.tag-chip--add {
  border-style: dashed;
  border-color: color-mix(in srgb, var(--accent-primary) 55%, transparent);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-weight: 600;
}

.tag-chip--add:hover:not(:disabled) {
  border-color: var(--accent-primary);
  background: color-mix(in srgb, var(--accent-primary) 20%, transparent);
  color: var(--accent-primary-text);
}

.tag-chip:hover:not(:disabled):not(.tag-chip--active) {
  border-color: var(--border-strong);
  color: var(--text-primary);
}

.tag-chip.tag-chip--active {
  background: var(--accent-primary);
  color: var(--text-on-accent);
  border-color: var(--accent-primary);
}

.tag-chip:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.add-tag-form {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 6px 3px 10px;
  border-radius: var(--radius-full);
  border: 1px solid var(--accent-primary);
  background: var(--bg-surface);
}

.add-tag-input {
  width: 96px;
  border: none;
  outline: none;
  background: transparent;
  color: var(--text-primary);
  font-size: 0.85rem;
}

.add-tag-action {
  width: 24px;
  height: 24px;
  border: none;
  border-radius: var(--radius-full);
  background: transparent;
  color: var(--text-secondary);
  display: grid;
  place-items: center;
}

.add-tag-action:hover {
  background: var(--bg-surface-muted);
  color: var(--text-primary);
}
</style>
