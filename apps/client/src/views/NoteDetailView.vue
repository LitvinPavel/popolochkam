<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowLeft, Loader2 } from 'lucide-vue-next'
import NoteDetailPanel from '@/components/inbox/NoteDetailPanel.vue'
import { useNotesStore } from '@/stores/notesStore'

const route = useRoute()
const router = useRouter()
const store = useNotesStore()

const noteId = computed(() => (typeof route.params.id === 'string' ? route.params.id : ''))

const note = computed(() => store.notes.find((n) => n.id === noteId.value) ?? null)

function goBack() {
  if (typeof window !== 'undefined' && window.history.length > 1) {
    router.back()
    return
  }
  void router.push('/inbox')
}

function handleSelectNote(targetId: string) {
  if (!targetId || targetId === noteId.value) return
  void router.push({ name: 'note-detail', params: { id: targetId } })
}

function handleDelete(id: string) {
  store.deleteNote(id)
  if (typeof window !== 'undefined' && window.history.length > 1) {
    router.back()
    return
  }
  void router.replace('/inbox')
}
</script>

<template>
  <main class="note-detail-page">
    <div class="note-detail-topbar">
      <button type="button" class="back-btn" @click="goBack">
        <ArrowLeft :size="17" />
        <span>Назад к списку</span>
      </button>
    </div>

    <div v-if="store.isInitialLoading && !note" class="note-state-card">
      <Loader2 :size="22" class="spin-icon" />
      <p class="note-state-title">Загружаем заметку…</p>
    </div>

    <div v-else-if="!note" class="note-state-card">
      <p class="note-state-title">Заметка не найдена</p>
      <p class="note-state-subtitle">
        Возможно, она была удалена или ещё не синхронизировалась.
      </p>
      <button type="button" class="state-back-btn" @click="router.push('/inbox')">
        Перейти в Полочки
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
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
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
}
</style>
