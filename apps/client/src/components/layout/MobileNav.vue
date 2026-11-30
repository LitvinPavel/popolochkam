<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { Inbox, Mic, Sparkles, User } from 'lucide-vue-next'

interface Props {
  pendingCount: number
  openQuestionsCount: number
}

const props = defineProps<Props>()
const route = useRoute()

const tabs = computed(() => [
  { to: '/', label: 'Запись', icon: Mic, badge: 0 },
  { to: '/inbox', label: 'Полочки', icon: Inbox, badge: props.pendingCount },
  { to: '/questions', label: 'Вопросы', icon: Sparkles, badge: props.openQuestionsCount },
  { to: '/profile', label: 'Профиль', icon: User, badge: 0 }
])
</script>

<template>
  <nav class="mobile-nav" aria-label="Нижняя навигация">
    <RouterLink
      v-for="tab in tabs"
      :key="tab.to"
      :to="tab.to"
      class="mobile-tab"
      :class="{ 'mobile-tab--active': route.path === tab.to }"
    >
      <span class="tab-icon-wrap">
        <component :is="tab.icon" :size="20" />
        <span v-if="tab.badge > 0" class="tab-badge">{{ tab.badge }}</span>
      </span>
      <span class="tab-label">{{ tab.label }}</span>
    </RouterLink>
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
  grid-template-columns: repeat(4, 1fr);
  padding: 6px 8px calc(6px + var(--safe-bottom));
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
}

@media (min-width: 820px) {
  .mobile-nav {
    display: none;
  }
}
</style>
