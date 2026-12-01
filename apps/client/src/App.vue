<script setup lang="ts">
import { onMounted } from 'vue'
import { RouterView, useRoute, useRouter } from 'vue-router'
import AppHeader from '@/components/layout/AppHeader.vue'
import MobileNav from '@/components/layout/MobileNav.vue'
import { useTheme } from '@/composables/useTheme'
import { useAuthStore } from '@/stores/authStore'
import { useNotesStore } from '@/stores/notesStore'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()
const store = useNotesStore()
const { theme, toggleTheme } = useTheme()

onMounted(async () => {
  await authStore.init()
  await store.init()
})

async function handleLogout() {
  await authStore.signOut()
  await store.onAuthSignedOut()
  await router.replace('/login')
}
</script>

<template>
  <div class="app-shell">
    <AppHeader
      :health="store.syncHealth"
      :pending-count="store.pendingCount"
      :last-sync-error="store.lastSyncError"
      :open-questions-count="store.openAiQuestions.length"
      :theme="theme"
      :show-logout="authStore.isAuthEnabled && authStore.isAuthenticated"
      :user-email="authStore.userEmail"
      @toggle-theme="toggleTheme"
      @sync-now="store.triggerSyncNow"
      @logout="handleLogout"
    />

    <div class="app-content">
      <RouterView />
    </div>

    <MobileNav
      v-if="route.path !== '/login' && authStore.isAuthenticated"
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
