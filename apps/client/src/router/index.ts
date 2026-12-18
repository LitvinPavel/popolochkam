import { createRouter, createWebHistory } from 'vue-router'
import AssistantView from '@/views/AssistantView.vue'
import AiLimitsView from '@/views/AiLimitsView.vue'
import BrainView from '@/views/BrainView.vue'
import CaptureView from '@/views/CaptureView.vue'
import InboxView from '@/views/InboxView.vue'
import NoteDetailView from '@/views/NoteDetailView.vue'
import TasksView from '@/views/TasksView.vue'
import ProfileView from '@/views/ProfileView.vue'
import AuthView from '@/views/AuthView.vue'
import InviteView from '@/views/InviteView.vue'
import PreviewView from '@/views/PreviewView.vue'
import { useAuthStore } from '@/stores/authStore'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/welcome', name: 'preview', component: PreviewView },
    { path: '/login', name: 'login', component: AuthView },
    { path: '/invite/:token', name: 'invite', component: InviteView },
    { path: '/', name: 'capture', component: CaptureView },
    { path: '/tasks', name: 'tasks', component: TasksView },
    { path: '/tasks/:id', name: 'task-detail', component: NoteDetailView },
    { path: '/ideas', name: 'ideas', component: InboxView },
    { path: '/inbox', redirect: '/ideas' },
    { path: '/inbox/:id', name: 'note-detail', component: NoteDetailView },
    { path: '/notes/:id', redirect: (to) => `/inbox/${to.params.id}` },
    { path: '/assistant', name: 'assistant', component: AssistantView },
    { path: '/brain', name: 'brain', component: BrainView, meta: { requiresSuperadmin: true } },
    { path: '/brain/limits', name: 'brain-limits', component: AiLimitsView, meta: { requiresSuperadmin: true } },
    { path: '/settings', redirect: '/settings/profile' },
    { path: '/settings/:section(profile|spaces|ai|channels|app|faq)', name: 'settings', component: ProfileView },
    { path: '/profile', redirect: '/settings/profile' }
  ]
})

const PUBLIC_PATHS = new Set(['/welcome', '/login'])

router.beforeEach(async (to) => {
  const authStore = useAuthStore()
  await authStore.init()

  if (authStore.isAuthEnabled && !authStore.isAuthenticated && !PUBLIC_PATHS.has(to.path)) {
    if (to.path === '/') {
      return { path: '/welcome' }
    }
    return {
      path: '/login',
      query: to.fullPath && to.fullPath !== '/' ? { redirect: to.fullPath } : undefined
    }
  }
  if (to.meta.requiresSuperadmin && !authStore.isSuperadmin) {
    return { path: '/' }
  }
  if (PUBLIC_PATHS.has(to.path) && authStore.isAuthenticated) {
    const redirect = typeof to.query.redirect === 'string' ? to.query.redirect : '/'
    return redirect.startsWith('/') ? redirect : '/'
  }
  return true
})
