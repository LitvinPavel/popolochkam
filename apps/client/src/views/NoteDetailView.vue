<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowLeft } from 'lucide-vue-next'
import NoteDetailPanel from '@/components/inbox/NoteDetailPanel.vue'
import { useNotesStore } from '@/stores/notesStore'

import { resolveNoteKind } from '@/utils/formatters'

const route = useRoute()
const router = useRouter()
const store = useNotesStore()

const noteId = computed(() => (typeof route.params.id === 'string' ? route.params.id : ''))

const note = computed(() => store.notes.find((n) => n.id === noteId.value) ?? null)

const fallbackBackPath = computed(() => {
  if (route.name === 'task-detail') return '/tasks'
  if (note.value && resolveNoteKind(note.value) === 'task') return '/tasks'
  return '/ideas'
})

function goBack() {
  if (typeof window !== 'undefined' && window.history.length > 1) {
    router.back()
    return
  }
  void router.push(fallbackBackPath.value)
}

function handleSelectNote(targetId: string) {
  if (!targetId || targetId === noteId.value) return
  const target = store.notes.find((n) => n.id === targetId)
  const routeName = target && resolveNoteKind(target) === 'task' ? 'task-detail' : 'note-detail'
  void router.push({ name: routeName, params: { id: targetId } })
}

function handleDelete(id: string) {
  const backTo = fallbackBackPath.value
  store.deleteNote(id)
  if (typeof window !== 'undefined' && window.history.length > 1) {
    router.back()
    return
  }
  void router.replace(backTo)
}

let swipeStartX = 0
let swipeStartY = 0
let swipeStartTime = 0

function onTouchStart(e: TouchEvent) {
  const touch = e.touches[0]
  if (!touch) return
  swipeStartX = touch.clientX
  swipeStartY = touch.clientY
  swipeStartTime = Date.now()
}

function onTouchEnd(e: TouchEvent) {
  const touch = e.changedTouches[0]
  if (!touch || !swipeStartTime) return
  const dt = Date.now() - swipeStartTime
  swipeStartTime = 0
  if (dt > 550) return
  const dx = touch.clientX - swipeStartX
  const dy = touch.clientY - swipeStartY
  if (dx > 70 && Math.abs(dx) > Math.abs(dy) * 1.5) {
    goBack()
  }
}
</script>

<template>
  <main
    class="note-detail-page"
    @touchstart.passive="onTouchStart"
    @touchend.passive="onTouchEnd"
  >
    <div class="note-detail-topbar">
      <button type="button" class="back-btn" @click="goBack">
        <ArrowLeft :size="17" />
        <span>Назад</span>
      </button>
    </div>

    <div v-if="store.isInitialLoading && !note" class="skeleton-card" style="padding: 20px; gap: 14px" aria-hidden="true">
      <span class="skeleton skeleton-line skeleton-line--lg" style="width: 66%; height: 24px" />
      <div style="display: flex; gap: 8px">
        <span class="skeleton skeleton-pill" style="width: 72px" />
        <span class="skeleton skeleton-pill" style="width: 84px" />
      </div>
      <span class="skeleton skeleton-line" style="width: 94%" />
      <span class="skeleton skeleton-line" style="width: 88%" />
      <span class="skeleton skeleton-line" style="width: 72%" />
    </div>

    <div v-else-if="!note" class="note-state-card">
      <p class="note-state-title">Заметка не найдена</p>
      <p class="note-state-subtitle">
        Возможно, она была удалена или ещё не синхронизировалась.
      </p>
      <button type="button" class="state-back-btn" @click="router.push('/ideas')">
        Перейти к Идеям
      </button>
    </div>

    <NoteDetailPanel
      v-else
      :note="note"
      :processing-step="store.processingSteps[note.id] ?? null"
      :resolve-audio="store.getPlayableAudioUrl"
      @toggle-action="store.toggleActionItem"
      @add-action="store.addActionItem"
      @append="store.appendToNote"
      @update-note="store.updateNoteFields"
      @transcribe="store.transcribeNote"
      @structure="store.structureNote"
      @reprocess="store.reprocessNote"
      @delete="handleDelete"
      @select-note="handleSelectNote"
    />
  </main>
</template>

<style scoped>
.note-detail-page {
  max-width: 780px;
  margin: 0 auto;
  padding: 12px 14px 36px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.note-detail-topbar {
  position: sticky;
  top: 0;
  z-index: 26;
  margin: -12px -14px 0;
  padding: calc(var(--safe-top) + 10px) 14px 10px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  background: color-mix(in srgb, var(--bg-canvas) 90%, transparent);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
}

.back-btn {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 7px 13px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-primary);
  font-size: 0.875rem;
  font-weight: 600;
  transition: background-color 0.15s ease, border-color 0.15s ease;
}

.back-btn:hover {
  background: var(--bg-surface-hover);
  border-color: var(--border-strong);
}

.note-state-card {
  padding: 48px 20px;
  text-align: center;
  border-radius: var(--radius-lg);
  border: 1px dashed var(--border-strong);
  background: var(--bg-surface);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
}

.note-state-title {
  margin: 0;
  font-weight: 600;
  font-size: 1rem;
}

.note-state-subtitle {
  margin: 0;
  font-size: 0.88rem;
  color: var(--text-secondary);
}

.state-back-btn {
  margin-top: 6px;
  padding: 8px 16px;
  border-radius: var(--radius-full);
  border: none;
  background: var(--accent-primary);
  color: var(--text-on-accent);
  font-size: 0.86rem;
  font-weight: 600;
}

.spin-icon {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

@media (min-width: 960px) {
  .note-detail-page {
    padding: 24px;
    gap: 16px;
  }

  .note-detail-topbar {
    margin: -24px -24px 0;
    padding: 16px 24px 10px;
  }
}
</style>
