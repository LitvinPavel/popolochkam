<script setup lang="ts">
import { RouterLink, useRoute } from 'vue-router'
import { CheckSquare, Lightbulb, Mic, Settings, Sparkles } from 'lucide-vue-next'
import { useSettingsDrawer } from '@/composables/useSettingsDrawer'

interface Props {
  pendingCount: number
}

const props = defineProps<Props>()
const route = useRoute()
const { open: openSettingsDrawer } = useSettingsDrawer()
</script>

<template>
  <nav class="mobile-nav" aria-label="Нижняя навигация">
    <RouterLink
      to="/"
      class="mobile-tab"
      :class="{ 'mobile-tab--active': route.path === '/' }"
    >
      <span class="tab-icon-wrap">
        <Mic :size="20" />
      </span>
      <span class="tab-label">Запись</span>
    </RouterLink>

    <RouterLink
      to="/tasks"
      class="mobile-tab"
      :class="{ 'mobile-tab--active': route.path === '/tasks' }"
    >
      <span class="tab-icon-wrap">
        <CheckSquare :size="20" />
        <span v-if="props.pendingCount > 0" class="tab-badge">{{ props.pendingCount }}</span>
      </span>
      <span class="tab-label">Дела</span>
    </RouterLink>

    <RouterLink
      to="/ideas"
      class="mobile-tab"
      :class="{ 'mobile-tab--active': route.path === '/ideas' || route.path.startsWith('/inbox/') }"
    >
      <span class="tab-icon-wrap">
        <Lightbulb :size="20" />
      </span>
      <span class="tab-label">Идеи</span>
    </RouterLink>

    <RouterLink
      to="/assistant"
      class="mobile-tab"
      :class="{ 'mobile-tab--active': route.path === '/assistant' }"
    >
      <span class="tab-icon-wrap">
        <Sparkles :size="20" />
      </span>
      <span class="tab-label">Ассистент</span>
    </RouterLink>

    <button
      type="button"
      class="mobile-tab mobile-tab-btn"
      :class="{ 'mobile-tab--active': route.path.startsWith('/settings') }"
      @click="openSettingsDrawer()"
    >
      <span class="tab-icon-wrap">
        <Settings :size="20" />
      </span>
      <span class="tab-label">Настройки</span>
    </button>
  </nav>
</template>

<style scoped>
.mobile-nav {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 30;
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  padding: 6px 4px calc(6px + var(--safe-bottom));
  background: color-mix(in srgb, var(--bg-surface) 92%, transparent);
  backdrop-filter: blur(14px);
  -webkit-backdrop-filter: blur(14px);
  border-top: 1px solid var(--border-subtle);
}

.mobile-tab {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 3px;
  padding: 6px 4px;
  text-decoration: none;
  color: var(--text-muted);
  font-size: 0.72rem;
  font-weight: 500;
  border-radius: var(--radius-md);
}

.mobile-tab-btn {
  border: none;
  background: transparent;
}

.mobile-tab--active {
  color: var(--accent-primary-text);
}

.tab-icon-wrap {
  position: relative;
  display: inline-flex;
}

.tab-badge {
  position: absolute;
  top: -5px;
  right: -10px;
  min-width: 16px;
  height: 16px;
  padding: 0 4px;
  border-radius: var(--radius-full);
  background: var(--accent-primary);
  color: var(--text-on-accent);
  font-size: 0.65rem;
  font-weight: 700;
  display: grid;
  place-items: center;
}

.tab-label {
  line-height: 1.1;
  white-space: nowrap;
}

@media (min-width: 820px) {
  .mobile-nav {
    display: none;
  }
}
</style>
