<script setup lang="ts">
import { Hash } from 'lucide-vue-next'

interface Props {
  tags: string[]
  selectedTag: string | null
  disabled?: boolean
}

interface Emits {
  select: [tag: string | null]
}

const props = withDefaults(defineProps<Props>(), {
  disabled: false
})
const emit = defineEmits<Emits>()

function toggleTag(tag: string) {
  if (props.disabled) return
  emit('select', props.selectedTag === tag ? null : tag)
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
  </div>
</template>

<style scoped>
.tag-picker {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
}

.tag-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 7px 13px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 0.875rem;
  font-weight: 500;
  transition: all 0.15s ease;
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
</style>
