import { computed, ref, shallowRef } from 'vue'
import { defineStore } from 'pinia'
import { INITIAL_MOCK_NOTES } from '@/data/mockNotes'
import type { FlattenedAiQuestion, Note, SyncHealth } from '@/types/note'

function uid(prefix: string): string {
  return `${prefix}-${Math.random().toString(36).slice(2, 9)}`
}

export const useNotesStore = defineStore('notes', () => {
  const notes = ref<Note[]>(structuredClone(INITIAL_MOCK_NOTES))
  const isOffline = shallowRef(false)
  const isSyncing = shallowRef(false)

  const sortedNotes = computed(() =>
    [...notes.value].sort(
      (a, b) => new Date(b.recorded_at).getTime() - new Date(a.recorded_at).getTime()
    )
  )

  const pendingCount = computed(
    () =>
      notes.value.filter((n) => n.status === 'pending_sync' || n.status === 'uploading').length
  )

  const syncHealth = computed<SyncHealth>(() => {
    if (isOffline.value) return 'offline'
    if (isSyncing.value) return 'syncing'
    if (pendingCount.value > 0) return 'pending'
    return 'synced'
  })

  const allTags = computed(() => {
    const set = new Set<string>()
    for (const note of notes.value) {
      for (const tag of note.tags) {
        set.add(tag)
      }
    }
    return [...set].sort((a, b) => a.localeCompare(b, 'ru'))
  })

  const openAiQuestions = computed<FlattenedAiQuestion[]>(() =>
    collectAiQuestions(sortedNotes.value, false)
  )

  const allAiQuestions = computed<FlattenedAiQuestion[]>(() =>
    collectAiQuestions(sortedNotes.value, 'all')
  )

  function collectAiQuestions(
    list: Note[],
    filterResolved: boolean | 'all'
  ): FlattenedAiQuestion[] {
    const result: FlattenedAiQuestion[] = []
    for (const note of list) {
      for (const q of note.ai_questions) {
        if (filterResolved === 'all' || q.resolved === filterResolved) {
          result.push({
            noteId: note.id,
            noteTitle: note.title,
            recordedAt: note.recorded_at,
            tags: note.tags,
            question: q
          })
        }
      }
    }
    return result
  }

  function addMockVoiceNote(durationSec: number, tag: string | null): Note {
    const nowIso = new Date().toISOString()
    const id = uid('n')
    const tags = tag ? [tag] : []
    const note: Note = {
      id,
      client_id: uid('c'),
      source: 'app',
      recorded_at: nowIso,
      duration_sec: Math.max(1, durationSec),
      audio_url: `mock://audio-${id}`,
      raw_transcript: null,
      title: tag ? `Голосовая заметка #${tag}` : 'Новая голосовая заметка',
      summary: isOffline.value
        ? 'Сохранено локально в офлайн-очереди. Отправится при появлении сети.'
        : 'Запись добавлена в очередь на распознавание…',
      action_items: [],
      ai_questions: [],
      tags,
      status: isOffline.value ? 'pending_sync' : 'queued',
      error_message: null,
      created_at: nowIso,
      updated_at: nowIso
    }
    notes.value.unshift(note)

    if (!isOffline.value) {
      simulateServerProcessing(note.id)
    }
    return note
  }

  function addMockTextNote(text: string, tag: string | null): Note {
    const nowIso = new Date().toISOString()
    const id = uid('n')
    const trimmed = text.trim()
    const firstSentence = trimmed.split(/[.!?]/)[0]?.trim() || 'Быстрая текстовая заметка'
    const note: Note = {
      id,
      client_id: uid('c'),
      source: 'app',
      recorded_at: nowIso,
      duration_sec: null,
      audio_url: null,
      raw_transcript: trimmed,
      title: firstSentence.slice(0, 64),
      summary: isOffline.value
        ? 'Текстовая заметка ждёт отправки на сервер для структурирования.'
        : 'Передано LLM для извлечения задач и вопросов…',
      action_items: [],
      ai_questions: [],
      tags: tag ? [tag] : [],
      status: isOffline.value ? 'pending_sync' : 'transcribed',
      error_message: null,
      created_at: nowIso,
      updated_at: nowIso
    }
    notes.value.unshift(note)

    if (!isOffline.value) {
      simulateTextStructuring(note.id, trimmed)
    }
    return note
  }

  function simulateServerProcessing(noteId: string) {
    setTimeout(() => {
      const target = notes.value.find((n) => n.id === noteId)
      if (!target || isOffline.value) return
      target.status = 'transcribed'
      target.raw_transcript =
        'Тестовая расшифровка GigaAM: проверить статус интеграции, подготовить список вопросов по дизайну интерфейса и не забыть отправить обновление в репозиторий.'
      target.summary = 'GigaAM завершил распознавание, запускаем структурирование LLM…'
      target.updated_at = new Date().toISOString()

      setTimeout(() => {
        const ready = notes.value.find((n) => n.id === noteId)
        if (!ready) return
        ready.status = 'structured'
        ready.title = 'Идеи после голосовой заметки'
        ready.summary =
          'Краткая выжимка из новой записи: зафиксированы шаги по дизайну и интеграции.'
        ready.action_items = [
          { id: uid('a'), text: 'Проверить UI на мобильном экране', done: false },
          { id: uid('a'), text: 'Зафиксировать прогресс в PROGRESS.md', done: false }
        ]
        ready.ai_questions = [
          {
            id: uid('q'),
            text: 'Какие сценарии за рулём ещё стоит упростить в интерфейсе записи?',
            resolved: false
          }
        ]
        ready.updated_at = new Date().toISOString()
      }, 1100)
    }, 900)
  }

  function simulateTextStructuring(noteId: string, rawText: string) {
    setTimeout(() => {
      const target = notes.value.find((n) => n.id === noteId)
      if (!target) return
      target.status = 'structured'
      target.summary =
        rawText.length > 110 ? `${rawText.slice(0, 107)}…` : rawText
      if (rawText.includes('?')) {
        target.ai_questions = [{ id: uid('q'), text: rawText, resolved: false }]
      } else {
        target.action_items = [{ id: uid('a'), text: rawText, done: false }]
      }
      target.updated_at = new Date().toISOString()
    }, 900)
  }

  function toggleOfflineMode() {
    isOffline.value = !isOffline.value
    if (!isOffline.value && pendingCount.value > 0) {
      simulateSyncAll()
    }
  }

  function simulateSyncAll() {
    if (isOffline.value || isSyncing.value) return
    const pending = notes.value.filter((n) => n.status === 'pending_sync')
    if (pending.length === 0) return

    isSyncing.value = true
    for (const item of pending) {
      item.status = 'uploading'
    }

    setTimeout(() => {
      for (const item of pending) {
        if (item.audio_url) {
          item.status = 'queued'
          simulateServerProcessing(item.id)
        } else {
          item.status = 'transcribed'
          simulateTextStructuring(item.id, item.raw_transcript ?? item.title)
        }
      }
      isSyncing.value = false
    }, 750)
  }

  function toggleActionItem(noteId: string, itemId: string) {
    const note = notes.value.find((n) => n.id === noteId)
    const item = note?.action_items.find((a) => a.id === itemId)
    if (item && note) {
      item.done = !item.done
      note.updated_at = new Date().toISOString()
    }
  }

  function toggleAiQuestion(noteId: string, questionId: string) {
    const note = notes.value.find((n) => n.id === noteId)
    const q = note?.ai_questions.find((item) => item.id === questionId)
    if (q && note) {
      q.resolved = !q.resolved
      note.updated_at = new Date().toISOString()
    }
  }

  function reprocessNote(noteId: string) {
    const note = notes.value.find((n) => n.id === noteId)
    if (!note || isOffline.value) return
    note.error_message = null
    note.status = 'transcribed'
    note.summary = 'Повторная обработка через LLM…'
    simulateTextStructuring(note.id, note.raw_transcript ?? note.title)
  }

  function deleteNote(noteId: string) {
    notes.value = notes.value.filter((n) => n.id !== noteId)
  }

  return {
    notes,
    sortedNotes,
    isOffline,
    isSyncing,
    pendingCount,
    syncHealth,
    allTags,
    openAiQuestions,
    allAiQuestions,
    addMockVoiceNote,
    addMockTextNote,
    toggleOfflineMode,
    simulateSyncAll,
    toggleActionItem,
    toggleAiQuestion,
    reprocessNote,
    deleteNote
  }
})
