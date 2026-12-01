import type { FlattenedAiQuestion, Note, NoteSource, NoteStatus } from '@/types/note'

export function formatDuration(seconds: number | null): string {
  if (seconds === null || seconds < 0) return '00:00'
  const mins = Math.floor(seconds / 60)
  const secs = Math.floor(seconds % 60)
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`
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

export function statusLabel(status: NoteStatus): string {
  const map: Record<NoteStatus, string> = {
    pending_sync: 'Ждёт сети',
    uploading: 'Отправка…',
    queued: 'В очереди',
    transcribed: 'Распознано',
    structured: 'Готово',
    failed: 'Ошибка'
  }
  return map[status]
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

  if (note.ai_questions.length > 0) {
    lines.push('## Запросы для AI')
    for (const q of note.ai_questions) {
      lines.push(`- [${q.resolved ? 'x' : ' '}] ${q.text}`)
    }
    lines.push('')
  }

  if (note.raw_transcript) {
    lines.push('## Расшифровка', '', note.raw_transcript, '')
  }

  return lines.join('\n')
}

export function questionsToMarkdown(items: FlattenedAiQuestion[]): string {
  if (items.length === 0) return ''
  const lines = ['# Готовые промпты для AI', '']
  items.forEach((entry, idx) => {
    const tags = entry.tags.length > 0 ? ` (${entry.tags.map((t) => `#${t}`).join(' ')})` : ''
    lines.push(
      `${idx + 1}. **${entry.question.text}**`,
      `   _Контекст: ${entry.noteTitle} · ${formatRecordedAt(entry.recordedAt)}${tags}_`
    )
  })
  return lines.join('\n')
}

export interface PromptSegment {
  text: string
  isPlaceholder: boolean
}

const PLACEHOLDER_RE = /(\[вписать:[^\]]*\])/gi

export function splitPromptPlaceholders(text: string): PromptSegment[] {
  if (!text) return []
  return text
    .split(PLACEHOLDER_RE)
    .filter((part) => part.length > 0)
    .map((part) => ({
      text: part,
      isPlaceholder: /^\[вписать:[^\]]*\]$/i.test(part)
    }))
}
