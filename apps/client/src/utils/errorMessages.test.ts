import { describe, expect, it } from 'vitest'
import { humanizeError, humanizeHttpStatus } from './errorMessages'

describe('errorMessages', () => {
  it('translates browser fetch failures into Russian network messages', () => {
    expect(humanizeError(new TypeError('Failed to fetch'))).toBe(
      'Нет связи с сервером. Проверьте подключение к интернету и попробуйте снова.'
    )
    expect(humanizeError(new Error('fetch failed'))).toBe(
      'Нет связи с сервером. Проверьте подключение к интернету и попробуйте снова.'
    )
    expect(humanizeError(new Error('Load failed'))).toBe(
      'Нет связи с сервером. Проверьте подключение к интернету и попробуйте снова.'
    )
  })

  it('translates timeout and HTML/JSON proxy errors', () => {
    expect(humanizeError(new DOMException('The operation was aborted', 'AbortError'))).toBe(
      'Сервер отвечает слишком долго. Попробуйте ещё раз через несколько секунд.'
    )
    expect(humanizeError(new Error("Unexpected token '<', \"<!DOCTYPE \" is not valid JSON"))).toBe(
      'Сервер временно недоступен (некорректный ответ). Попробуйте чуть позже.'
    )
  })

  it('translates HTTP status codes while preserving Russian server details', () => {
    expect(humanizeHttpStatus(401)).toBe('Сессия истекла. Войдите в аккаунт заново.')
    expect(humanizeHttpStatus(503)).toBe('Сервер временно недоступен. Попробуйте через минуту.')
    expect(humanizeHttpStatus(400, 'Файл аудио повреждён')).toBe('Файл аудио повреждён')
  })

  it('falls back cleanly for unknown English errors', () => {
    expect(humanizeError(new Error('Something unexpected happened'), 'Не удалось загрузить')).toBe(
      'Не удалось загрузить'
    )
  })
})
