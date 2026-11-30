import { createRouter, createWebHistory } from 'vue-router'
import CaptureView from '@/views/CaptureView.vue'
import InboxView from '@/views/InboxView.vue'
import AiQuestionsView from '@/views/AiQuestionsView.vue'
import ProfileView from '@/views/ProfileView.vue'
import AuthView from '@/views/AuthView.vue'
import { useAuthStore } from '@/stores/authStore'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', name: 'login', component: AuthView },
    { path: '/', name: 'capture', component: CaptureView },
    { path: '/inbox', name: 'inbox', component: InboxView },
    { path: '/questions', name: 'questions', component: AiQuestionsView },
    { path: '/profile', name: 'profile', component: ProfileView }
  ]
})

router.beforeEach(async (to) => {
  const authStore = useAuthStore()
  await authStore.init()

  if (authStore.isAuthEnabled && !authStore.isAuthenticated && to.path !== '/login') {
    return '/login'
  }
  if (to.path === '/login' && authStore.isAuthenticated) {
    return '/'
  }
  return true
})
