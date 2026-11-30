import type { Note } from '@/types/note'
import type { PendingQueueItem } from '@/services/storage/StorageAdapter'
import type { SyncTransport } from './SyncQueueService'

function uid(prefix: string): string {
  return `${prefix}-${Math.random().toString(36).slice(2, 9)}`
}

/**
 * Временный транспорт для Микрозадачи 2 (до подключения FastAPI в Микрозадаче 4).
 * Имитирует ответ сервера и сохраняет локальную ссылку idb:// для прослушивания записи.
 */
export class MockSyncTransport implements SyncTransport {
  async uploadAudio(item: PendingQueueItem): Promise<Note> {
    await new Promise((resolve) => setTimeout(resolve, 600))
    const nowIso = new Date().toISOString()
    return {
      id: `srv-${item.client_id}`,
      client_id: item.client_id,
      source: item.source,
      recorded_at: item.recorded_at,
      duration_sec: item.duration_sec,
      audio_url: `idb://${item.client_id}`,
      raw_transcript:
        'Локальная голосовая запись сохранена в IndexedDB. На Этапе 3–4 её расшифрует GigaAM и структурирует LLM.',
      title: item.hint_tag ? `Голосовая заметка #${item.hint_tag}` : 'Голосовая заметка',
      summary: 'Запись успешно синхронизирована (локальный мок-режим сервера).',
      action_items: [
        { id: uid('a'), text: 'Прослушать запись и проверить качество звука', done: false }
      ],
      ai_questions: [],
      tags: item.hint_tag ? [item.hint_tag] : [],
      status: 'structured',
      error_message: null,
      created_at: item.created_at,
      updated_at: nowIso
    }
  }

  async uploadText(item: PendingQueueItem): Promise<Note> {
    await new Promise((resolve) => setTimeout(resolve, 450))
    const nowIso = new Date().toISOString()
    const raw = (item.text ?? '').trim()
    const firstSentence = raw.split(/[.!?]/)[0]?.trim() || 'Текстовая заметка'
    const isQuestion = raw.includes('?')

    return {
      id: `srv-${item.client_id}`,
      client_id: item.client_id,
      source: item.source,
      recorded_at: item.recorded_at,
      duration_sec: null,
      audio_url: null,
      raw_transcript: raw,
      title: firstSentence.slice(0, 64),
      summary: raw.length > 110 ? `${raw.slice(0, 107)}…` : raw,
      action_items: isQuestion ? [] : [{ id: uid('a'), text: raw, done: false }],
      ai_questions: isQuestion ? [{ id: uid('q'), text: raw, resolved: false }] : [],
      tags: item.hint_tag ? [item.hint_tag] : [],
      status: 'structured',
      error_message: null,
      created_at: item.created_at,
      updated_at: nowIso
    }
  }
}
