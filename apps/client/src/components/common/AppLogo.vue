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
      <linearGradient id="popolochkamLogoGrad" x1="2" y1="2" x2="34" y2="34" gradientUnits="userSpaceOnUse">
        <stop offset="0%" stop-color="#6366F1" />
        <stop offset="100%" stop-color="#2563EB" />
      </linearGradient>
    </defs>

    <rect x="1" y="1" width="34" height="34" rx="9.5" fill="url(#popolochkamLogoGrad)" />
    <rect x="1.5" y="1.5" width="33" height="33" rx="9" stroke="#FFFFFF" stroke-opacity="0.22" />

    <!-- Верхняя полка: голосовой сигнал -->
    <rect x="9" y="8" width="2" height="4" rx="1" fill="#E0E7FF" />
    <rect x="12.5" y="6" width="2" height="6" rx="1" fill="#FFFFFF" />
    <rect x="16" y="7.5" width="2" height="4.5" rx="1" fill="#E0E7FF" />
    <rect x="19.5" y="9" width="2" height="3" rx="1" fill="#C7D2FE" />
    <rect x="23" y="8.25" width="4.5" height="3.75" rx="1.2" fill="#7DD3FC" />
    <rect x="7" y="13" width="22" height="2" rx="1" fill="#FFFFFF" />

    <!-- Средняя полка: структурированные блоки -->
    <rect x="8.5" y="16.75" width="8" height="3.75" rx="1.2" fill="#FFFFFF" fill-opacity="0.96" />
    <rect x="18" y="17.5" width="4.5" height="3" rx="1.1" fill="#7DD3FC" />
    <rect x="24" y="16.75" width="3.5" height="3.75" rx="1.2" fill="#C7D2FE" />
    <rect x="7" y="21.5" width="22" height="2" rx="1" fill="#FFFFFF" />

    <!-- Нижняя полка: задачи и заметки -->
    <rect x="8.5" y="25" width="3.5" height="3.5" rx="1" fill="#6EE7B7" />
    <rect x="13.5" y="25.5" width="9.5" height="3" rx="1.2" fill="#FFFFFF" fill-opacity="0.96" />
    <rect x="24.5" y="25" width="3" height="3.5" rx="1" fill="#C7D2FE" />
    <rect x="7" y="29.5" width="22" height="2" rx="1" fill="#FFFFFF" />
  </svg>
</template>

<style scoped>
.app-logo {
  display: block;
  flex-shrink: 0;
  filter: drop-shadow(0 3px 8px rgba(37, 99, 235, 0.28));
}
</style>
