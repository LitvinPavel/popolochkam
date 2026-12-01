import { describe, expect, it } from 'vitest'
import { splitPromptPlaceholders } from './formatters'

describe('splitPromptPlaceholders', () => {
  it('splits [вписать: ...] placeholders from regular text', () => {
    const input = 'Составь претензию по заказу [вписать: номер заказа] от [вписать: дата].'
    expect(splitPromptPlaceholders(input)).toEqual([
      { text: 'Составь претензию по заказу ', isPlaceholder: false },
      { text: '[вписать: номер заказа]', isPlaceholder: true },
      { text: ' от ', isPlaceholder: false },
      { text: '[вписать: дата]', isPlaceholder: true },
      { text: '.', isPlaceholder: false }
    ])
  })

  it('returns plain segment when there are no placeholders', () => {
    expect(splitPromptPlaceholders('Обычный готовый промпт без вставок')).toEqual([
      { text: 'Обычный готовый промпт без вставок', isPlaceholder: false }
    ])
  })
})
