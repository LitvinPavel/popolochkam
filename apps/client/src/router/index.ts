import { createRouter, createWebHistory } from 'vue-router'
import CaptureView from '@/views/CaptureView.vue'
import InboxView from '@/views/InboxView.vue'
import AiQuestionsView from '@/views/AiQuestionsView.vue'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'capture', component: CaptureView },
    { path: '/inbox', name: 'inbox', component: InboxView },
    { path: '/questions', name: 'questions', component: AiQuestionsView }
  ]
})
