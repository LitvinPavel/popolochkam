import type { Note, NoteSource, NoteStatus } from '@/types/note'

export function formatDuration(seconds: number | null): string {
  if (seconds === null || seconds < 0) return '00:00'
  const mins = Math.floor(seconds / 60)
  const secs = Math.floor(seconds % 60)
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`
}

export function pluralizeNotes(count: number): string {
  const abs = Math.abs(count) % 100
  const lastDigit = abs % 10
  if (abs >= 11 && abs <= 19) return 'заметок'
  if (lastDigit === 1) return 'заметка'
  if (lastDigit >= 2 && lastDigit <= 4) return 'заметки'
  return 'заметок'
}

export function formatRecordedAt(iso: string): string {
  const date = new Date(iso)
  const now = new Date()
  const isToday =
    date.getDate() === now.getDate() &&
    date.getMonth() === now.getMonth() &&
    date.getFullYear() === now.getFullYear()

  const time = new Intl.DateTimeFormat('ru-RU', {
    hour: '2-digit',
    minute: '2-digit'
  }).format(date)

  if (isToday) {
    return `Сегодня, ${time}`
  }

  const yesterday = new Date(now)
  yesterday.setDate(now.getDate() - 1)
  const isYesterday =
    date.getDate() === yesterday.getDate() &&
    date.getMonth() === yesterday.getMonth() &&
    date.getFullYear() === yesterday.getFullYear()

  if (isYesterday) {
    return `Вчера, ${time}`
  }

  const day = new Intl.DateTimeFormat('ru-RU', {
    day: 'numeric',
    month: 'short'
  }).format(date)
  return `${day}, ${time}`
}

export function formatDueAt(iso: string, now = new Date()): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''

  const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate())
  const diffDays = Math.round(
    (startOfDay(date).getTime() - startOfDay(now).getTime()) / (24 * 60 * 60 * 1000)
  )

  const time = new Intl.DateTimeFormat('ru-RU', {
    hour: '2-digit',
    minute: '2-digit'
  }).format(date)

  if (diffDays === 0) return `Сегодня, ${time}`
  if (diffDays === 1) return `Завтра, ${time}`
  if (diffDays === -1) return `Вчера, ${time}`

  const day = new Intl.DateTimeFormat('ru-RU', {
    day: 'numeric',
    month: 'short'
  }).format(date)
  return `${day}, ${time}`
}

export function isDueOverdue(iso: string | null | undefined, now = new Date()): boolean {
  if (!iso) return false
  const ts = new Date(iso).getTime()
  return !Number.isNaN(ts) && ts < now.getTime()
}

export function toDatetimeLocalValue(iso: string | null | undefined): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}

export function fromDatetimeLocalValue(value: string): string | null {
  const trimmed = value.trim()
  if (!trimmed) return null
  const d = new Date(trimmed)
  if (Number.isNaN(d.getTime())) return null
  return d.toISOString()
}

export function statusLabel(status: NoteStatus): string {
  const map: Record<NoteStatus, string> = {
    pending_sync: 'Ожидает отправки',
    uploading: 'Отправляется…',
    queued: 'Распознаётся',
    transcribed: 'Структурируется',
    structured: 'Готово',
    failed: 'Ошибка'
  }
  return map[status]
}

export interface LifecycleStage {
  key: 'recorded' | 'pending' | 'transcribing' | 'structuring' | 'done'
  label: string
  state: 'done' | 'active' | 'pending' | 'error'
}

export function getNoteLifecycleStages(
  status: NoteStatus,
  processingStep?: 'transcribing' | 'structuring' | 'appending' | null
): LifecycleStage[] {
  const labels: Array<{ key: LifecycleStage['key']; label: string }> = [
    { key: 'recorded', label: 'Записано' },
    { key: 'pending', label: 'Ожидает отправки' },
    { key: 'transcribing', label: 'Распознаётся' },
    { key: 'structuring', label: 'Структурируется' },
    { key: 'done', label: 'Готово' }
  ]

  let activeIndex = 4
  if (processingStep === 'transcribing') activeIndex = 2
  else if (processingStep === 'structuring' || processingStep === 'appending') activeIndex = 3
  else if (status === 'pending_sync' || status === 'uploading') activeIndex = 1
  else if (status === 'queued') activeIndex = 2
  else if (status === 'transcribed') activeIndex = 3
  else if (status === 'structured') activeIndex = 4
  else if (status === 'failed') activeIndex = 2

  return labels.map((stage, idx) => {
    if (status === 'failed') {
      if (idx < activeIndex) return { ...stage, state: 'done' }
      if (idx === activeIndex) return { ...stage, state: 'error' }
      return { ...stage, state: 'pending' }
    }
    if (status === 'structured' && !processingStep) {
      return { ...stage, state: 'done' }
    }
    if (idx < activeIndex) return { ...stage, state: 'done' }
    if (idx === activeIndex) return { ...stage, state: 'active' }
    return { ...stage, state: 'pending' }
  })
}

export function sourceLabel(source: NoteSource): string {
  const map: Record<NoteSource, string> = {
    app: 'Приложение',
    shortcuts: 'Shortcuts',
    watch: 'Apple Watch',
    telegram: 'Telegram'
  }
  return map[source]
}

export interface NoteKindMeta {
  id: 'task' | 'idea' | 'event' | 'note'
  label: string
  pluralLabel: string
  hint: string
}

export const NOTE_KIND_OPTIONS: NoteKindMeta[] = [
  { id: 'task', label: 'Задача', pluralLabel: 'Задачи', hint: 'Выполнить' },
  { id: 'idea', label: 'Идея', pluralLabel: 'Идеи', hint: 'Развивать' },
  { id: 'event', label: 'Событие', pluralLabel: 'События', hint: 'В календарь' },
  { id: 'note', label: 'Заметка', pluralLabel: 'Заметки', hint: 'В базу знаний' }
]

export function resolveNoteKind(note: Pick<Note, 'kind' | 'due_at' | 'action_items' | 'tags'>): 'task' | 'idea' | 'event' | 'note' {
  if (note.kind === 'task' || note.kind === 'idea' || note.kind === 'event' || note.kind === 'note') {
    return note.kind
  }
  if (note.due_at) return 'event'
  if (note.action_items.length > 0) return 'task'
  if (note.tags.some((t) => t.trim().toLowerCase() === 'идея')) return 'idea'
  return 'note'
}

export function noteKindLabel(kind: 'task' | 'idea' | 'event' | 'note'): string {
  return NOTE_KIND_OPTIONS.find((opt) => opt.id === kind)?.label ?? 'Заметка'
}

export function noteToMarkdown(note: Note): string {
  const tagsYaml = note.tags.map((t) => `"${t}"`).join(', ')
  const lines: string[] = [
    '---',
    `title: "${note.title.replace(/"/g, '\\"')}"`,
    `recorded_at: ${note.recorded_at}`,
    `source: ${note.source}`,
    `tags: [${tagsYaml}]`,
    '---',
    '',
    `# ${note.title}`,
    ''
  ]

  if (note.summary) {
    lines.push(`> ${note.summary}`, '')
  }

  if (note.action_items.length > 0) {
    lines.push('## Задачи')
    for (const item of note.action_items) {
      lines.push(`- [${item.done ? 'x' : ' '}] ${item.text}`)
    }
    lines.push('')
  }

  if (note.raw_transcript) {
    lines.push('## Расшифровка', '', note.raw_transcript, '')
  }

  return lines.join('\n')
}

export function noteListToClipboardText(note: Note): string {
  const lines: string[] = [note.title]
  for (const item of note.action_items) {
    lines.push(`${item.done ? '☑' : '☐'} ${item.text}`)
  }
  return lines.join('\n')
}

function toIcsUtc(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return (
    `${date.getUTCFullYear()}${pad(date.getUTCMonth() + 1)}${pad(date.getUTCDate())}` +
    `T${pad(date.getUTCHours())}${pad(date.getUTCMinutes())}${pad(date.getUTCSeconds())}Z`
  )
}

function escapeIcsText(value: string): string {
  return value
    .replace(/\\/g, '\\\\')
    .replace(/\r?\n/g, '\\n')
    .replace(/,/g, '\\,')
    .replace(/;/g, '\\;')
}

export function buildNoteIcs(note: Note): string {
  const start = note.due_at ? new Date(note.due_at) : new Date(note.recorded_at)
  const validStart = Number.isNaN(start.getTime()) ? new Date() : start
  const end = new Date(validStart.getTime() + 60 * 60 * 1000)

  const lines = [
    'BEGIN:VCALENDAR',
    'VERSION:2.0',
    'PRODID:-//Popolochkam//PWA//RU',
    'CALSCALE:GREGORIAN',
    'BEGIN:VEVENT',
    `UID:${note.id}@popolochkam.app`,
    `DTSTAMP:${toIcsUtc(new Date())}`,
    `DTSTART:${toIcsUtc(validStart)}`,
    `DTEND:${toIcsUtc(end)}`,
    `SUMMARY:${escapeIcsText(note.title)}`,
    ...(note.summary ? [`DESCRIPTION:${escapeIcsText(note.summary)}`] : []),
    'END:VEVENT',
    'END:VCALENDAR'
  ]
  return lines.join('\r\n')
}

export function downloadNoteIcs(note: Note): void {
  const ics = buildNoteIcs(note)
  const blob = new Blob([ics], { type: 'text/calendar;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `${note.title.slice(0, 40).replace(/\s+/g, '_') || 'event'}.ics`
  link.click()
  URL.revokeObjectURL(url)
}
