<script setup lang="ts">
interface Props {
  size?: number
}

withDefaults(defineProps<Props>(), {
  size: 32
})
</script>

<template>
  <svg
    :width="size"
    :height="size"
    viewBox="0 0 36 36"
    fill="none"
    xmlns="http://www.w3.org/2000/svg"
    class="app-logo"
    aria-hidden="true"
  >
    <defs>
      <linearGradient id="shelfVoiceGrad" x1="7" y1="10" x2="27" y2="10" gradientUnits="userSpaceOnUse">
        <stop offset="0%" stop-color="#FB7185" />
        <stop offset="100%" stop-color="#F97316" />
      </linearGradient>
      <linearGradient id="shelfAiGrad" x1="7" y1="18" x2="29" y2="18" gradientUnits="userSpaceOnUse">
        <stop offset="0%" stop-color="#818CF8" />
        <stop offset="100%" stop-color="#3B82F6" />
      </linearGradient>
      <linearGradient id="shelfDoneGrad" x1="7" y1="26" x2="24" y2="26" gradientUnits="userSpaceOnUse">
        <stop offset="0%" stop-color="#34D399" />
        <stop offset="100%" stop-color="#10B981" />
      </linearGradient>
    </defs>

    <rect x="1" y="1" width="34" height="34" rx="9.5" fill="#090B10" />
    <rect x="1.5" y="1.5" width="33" height="33" rx="9" stroke="#FFFFFF" stroke-opacity="0.14" />

    <!-- Верхняя полка: голос (коралловый) -->
    <rect x="8" y="8.5" width="16" height="4" rx="2" fill="url(#shelfVoiceGrad)" />
    <circle cx="27" cy="10.5" r="2" fill="#FB7185" />

    <!-- Средняя полка: структурирование AI (индиго/синий) -->
    <rect x="8" y="16" width="20" height="4" rx="2" fill="url(#shelfAiGrad)" />

    <!-- Нижняя полка: готово (мятно-зелёный) -->
    <rect x="8" y="23.5" width="13" height="4" rx="2" fill="url(#shelfDoneGrad)" />
    <rect x="23" y="23.5" width="5" height="4" rx="2" fill="#34D399" fill-opacity="0.45" />
  </svg>
</template>

<style scoped>
.app-logo {
  display: block;
  flex-shrink: 0;
}
</style>
