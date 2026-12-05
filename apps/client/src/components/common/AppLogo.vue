<script setup lang="ts">
interface Props {
  size?: number
}

withDefaults(defineProps<Props>(), {
  size: 32
})
</script>

<template>
  <img
    src="/logo.png"
    alt="По полочкам"
    :width="size"
    :height="size"
    class="app-logo"
    :style="{ width: `${size}px`, height: `${size}px` }"
  />
</template>

<style scoped>
.app-logo {
  display: block;
  flex-shrink: 0;
  border-radius: 26%;
  object-fit: cover;
  border: 1px solid rgba(56, 189, 248, 0.22);
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.35);
}
</style>
