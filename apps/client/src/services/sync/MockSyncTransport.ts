import type { Note } from '@/types/note'
import type { PendingQueueItem } from '@/services/storage/StorageAdapter'
import type { SyncTransport } from './SyncQueueService'

function uid(prefix: string): string {
  return `${prefix}-${Math.random().toString(36).slice(2, 9)}`
}

/**
 * Мок-транспорт для автономного режима без бэкенда.
 */
export class MockSyncTransport implements SyncTransport {
  async uploadAudio(item: PendingQueueItem): Promise<Note> {
    await new Promise((resolve) => setTimeout(resolve, 400))
    const nowIso = new Date().toISOString()
    return {
      id: item.target_note_id || `srv-${item.client_id}`,
      client_id: item.client_id,
      source: item.source,
      recorded_at: item.recorded_at,
      duration_sec: item.duration_sec,
      audio_url: `idb://${item.client_id}`,
      raw_transcript: 'Локальная голосовая запись сохранена в IndexedDB.',
      title: item.hint_tag ? `Голосовая заметка #${item.hint_tag}` : 'Голосовая заметка',
      summary: 'Запись успешно синхронизирована (локальный мок-режим сервера).',
      action_items: [
        { id: uid('a'), text: 'Прослушать запись и проверить качество звука', done: false }
      ],
      ai_prompts: [],
      ai_questions: [],
      tags: item.hint_tag ? [item.hint_tag] : [],
      status: 'structured',
      error_message: null,
      created_at: item.created_at,
      updated_at: nowIso
    }
  }

  async uploadText(item: PendingQueueItem): Promise<Note> {
    await new Promise((resolve) => setTimeout(resolve, 350))
    const nowIso = new Date().toISOString()
    const raw = (item.text ?? '').trim()
    const firstSentence = raw.split(/[.!?]/)[0]?.trim() || 'Текстовая заметка'
    const isQuestion = raw.includes('?')
    const prompts = isQuestion ? [{ id: uid('q'), text: raw, resolved: false }] : []

    return {
      id: item.target_note_id || `srv-${item.client_id}`,
      client_id: item.client_id,
      source: item.source,
      recorded_at: item.recorded_at,
      duration_sec: null,
      audio_url: null,
      raw_transcript: raw,
      title: firstSentence.slice(0, 64),
      summary: raw.length > 110 ? `${raw.slice(0, 107)}…` : raw,
      action_items: isQuestion ? [] : [{ id: uid('a'), text: raw, done: false }],
      ai_prompts: prompts,
      ai_questions: prompts,
      tags: item.hint_tag ? [item.hint_tag] : [],
      status: 'structured',
      error_message: null,
      created_at: item.created_at,
      updated_at: nowIso
    }
  }
}
