import { createRouter, createWebHistory } from 'vue-router'
import CaptureView from '@/views/CaptureView.vue'
import InboxView from '@/views/InboxView.vue'
import ProfileView from '@/views/ProfileView.vue'
import AuthView from '@/views/AuthView.vue'
import InviteView from '@/views/InviteView.vue'
import { useAuthStore } from '@/stores/authStore'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', name: 'login', component: AuthView },
    { path: '/invite/:token', name: 'invite', component: InviteView },
    { path: '/', name: 'capture', component: CaptureView },
    { path: '/inbox', name: 'inbox', component: InboxView },
    { path: '/profile', name: 'profile', component: ProfileView }
  ]
})

router.beforeEach(async (to) => {
  const authStore = useAuthStore()
  await authStore.init()

  if (authStore.isAuthEnabled && !authStore.isAuthenticated && to.path !== '/login') {
    return {
      path: '/login',
      query: to.fullPath && to.fullPath !== '/' ? { redirect: to.fullPath } : undefined
    }
  }
  if (to.path === '/login' && authStore.isAuthenticated) {
    const redirect = typeof to.query.redirect === 'string' ? to.query.redirect : '/'
    return redirect.startsWith('/') ? redirect : '/'
  }
  return true
})
