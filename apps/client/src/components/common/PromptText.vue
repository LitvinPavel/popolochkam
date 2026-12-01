<script setup lang="ts">
import { computed } from 'vue'
import { splitPromptPlaceholders } from '@/utils/formatters'

interface Props {
  text: string
}

const props = defineProps<Props>()
const segments = computed(() => splitPromptPlaceholders(props.text))
</script>

<template>
  <span class="prompt-text">
    <template v-for="(seg, idx) in segments" :key="idx">
      <mark v-if="seg.isPlaceholder" class="prompt-placeholder">{{ seg.text }}</mark>
      <template v-else>{{ seg.text }}</template>
    </template>
  </span>
</template>

<style scoped>
.prompt-text {
  word-break: break-word;
}

.prompt-placeholder {
  display: inline;
  padding: 1px 6px;
  border-radius: 5px;
  background: var(--status-warning-soft);
  color: var(--status-warning);
  font-weight: 600;
  border: 1px dashed color-mix(in srgb, var(--status-warning) 45%, transparent);
}
</style>
