<script setup lang="ts">
import { onMounted } from 'vue'
import { RouterView } from 'vue-router'
import AppHeader from '@/components/layout/AppHeader.vue'
import MobileNav from '@/components/layout/MobileNav.vue'
import { useTheme } from '@/composables/useTheme'
import { useNotesStore } from '@/stores/notesStore'

const store = useNotesStore()
const { theme, toggleTheme } = useTheme()

onMounted(() => {
  void store.init()
})
</script>

<template>
  <div class="app-shell">
    <AppHeader
      :health="store.syncHealth"
      :pending-count="store.pendingCount"
      :is-offline="store.isOffline"
      :open-questions-count="store.openAiQuestions.length"
      :theme="theme"
      @toggle-offline="store.toggleOfflineMode"
      @toggle-theme="toggleTheme"
      @sync-now="store.triggerSyncNow"
    />

    <div class="app-content">
      <RouterView />
    </div>

    <MobileNav
      :pending-count="store.pendingCount"
      :open-questions-count="store.openAiQuestions.length"
    />
  </div>
</template>

<style scoped>
.app-shell {
  min-height: 100dvh;
  display: flex;
  flex-direction: column;
}

.app-content {
  flex: 1;
  padding-bottom: calc(var(--nav-height) + var(--safe-bottom));
}

@media (min-width: 820px) {
  .app-content {
    padding-bottom: 16px;
  }
}
</style>
