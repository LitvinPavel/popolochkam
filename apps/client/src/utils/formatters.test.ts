import { describe, expect, it } from 'vitest'
import type { Note } from '@/types/note'
import {
  buildNoteIcs,
  getNoteLifecycleStages,
  noteListToClipboardText,
  statusLabel
} from './formatters'

function makeNote(overrides: Partial<Note> = {}): Note {
  return {
    id: 'n-1',
    client_id: 'c-1',
    source: 'app',
    recorded_at: '2026-12-01T10:00:00.000Z',
    duration_sec: null,
    audio_url: null,
    raw_transcript: 'Купить молоко и хлеб',
    title: 'Покупки',
    summary: 'Зайти в магазин',
    action_items: [
      { id: 'a-1', text: 'Молоко', done: false },
      { id: 'a-2', text: 'Хлеб', done: true }
    ],
    tags: ['покупки'],
    status: 'structured',
    due_at: '2026-12-02T15:00:00.000Z',
    error_message: null,
    created_at: '2026-12-01T10:00:00.000Z',
    updated_at: '2026-12-01T10:00:00.000Z',
    ...overrides
  }
}

describe('quick action formatters', () => {
  it('formats action_items with unicode checkboxes for clipboard', () => {
    const text = noteListToClipboardText(makeNote())
    expect(text).toBe('Покупки\n☐ Молоко\n☑ Хлеб')
  })

  it('builds a valid VCALENDAR payload using due_at when present', () => {
    const ics = buildNoteIcs(makeNote({ title: 'Встреча, команда' }))
    expect(ics).toContain('BEGIN:VCALENDAR')
    expect(ics).toContain('BEGIN:VEVENT')
    expect(ics).toContain('DTSTART:20261202T150000Z')
    expect(ics).toContain('DTEND:20261202T160000Z')
    expect(ics).toContain('SUMMARY:Встреча\\, команда')
    expect(ics).toContain('END:VCALENDAR')
  })

  it('maps transparent lifecycle stages for pending, active and failed notes', () => {
    expect(statusLabel('pending_sync')).toBe('Ожидает отправки')
    expect(statusLabel('queued')).toBe('Распознаётся')
    expect(statusLabel('transcribed')).toBe('Структурируется')

    const failedStages = getNoteLifecycleStages('failed')
    expect(failedStages.map((s) => s.label)).toEqual([
      'Записано',
      'Ожидает отправки',
      'Распознаётся',
      'Структурируется',
      'Готово'
    ])
    expect(failedStages.find((s) => s.key === 'transcribing')?.state).toBe('error')
  })
})
