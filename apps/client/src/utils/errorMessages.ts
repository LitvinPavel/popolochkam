const NETWORK_ERROR_PATTERNS = [
  /failed to fetch/i,
  /fetch failed/i,
  /load failed/i,
  /networkerror/i,
  /network request failed/i,
  /internet connection appears to be offline/i,
  /err_internet_disconnected/i,
  /err_connection_refused/i,
  /err_name_not_resolved/i,
  /err_network_changed/i,
  /err_connection_reset/i,
  /econnrefused/i,
  /enotfound/i
]

const TIMEOUT_ERROR_PATTERNS = [
  /aborterror/i,
  /the operation was aborted/i,
  /таймаут/i,
  /timed out/i,
  /timeout/i
]

const INVALID_RESPONSE_PATTERNS = [
  /unexpected token\s*'?</i,
  /is not valid json/i,
  /unexpected end of json/i,
  /json\.parse/i
]

function isUsefulDetail(detail: string): boolean {
  const trimmed = detail.trim()
  if (!trimmed) return false
  if (/^HTTP\s+\d{3}$/i.test(trimmed)) return false
  if (NETWORK_ERROR_PATTERNS.some((re) => re.test(trimmed))) return false
  if (INVALID_RESPONSE_PATTERNS.some((re) => re.test(trimmed))) return false
  return /[а-яА-ЯёЁ]/.test(trimmed)
}

export function humanizeHttpStatus(status: number, rawDetail?: string): string {
  if (rawDetail && isUsefulDetail(rawDetail)) {
    return rawDetail.trim()
  }

  switch (status) {
    case 400:
      return 'Некорректный запрос. Проверьте введённые данные.'
    case 401:
      return 'Сессия истекла. Войдите в аккаунт заново.'
    case 403:
      return 'Недостаточно прав для выполнения этого действия.'
    case 404:
      return 'Запрашиваемые данные не найдены.'
    case 408:
      return 'Сервер отвечает слишком долго. Попробуйте ещё раз.'
    case 413:
      return 'Файл слишком большой для загрузки.'
    case 422:
      return 'Не удалось обработать данные запроса.'
    case 429:
      return 'Слишком много запросов. Подождите немного и попробуйте снова.'
    case 500:
      return 'Внутренняя ошибка сервера. Попробуйте ещё раз чуть позже.'
    case 502:
    case 503:
    case 504:
      return 'Сервер временно недоступен. Попробуйте через минуту.'
    default:
      if (status >= 500) {
        return 'Ошибка на стороне сервера. Попробуйте чуть позже.'
      }
      if (status >= 400) {
        return 'Не удалось выполнить запрос. Проверьте данные и попробуйте снова.'
      }
      return 'Не удалось связаться с сервером.'
  }
}

export function humanizeError(
  err: unknown,
  fallback = 'Произошла ошибка. Попробуйте ещё раз.'
): string {
  if (err && typeof err === 'object' && 'status' in err && typeof err.status === 'number') {
    const rawMessage = err instanceof Error ? err.message : ''
    return humanizeHttpStatus(err.status, rawMessage)
  }

  const raw =
    err instanceof Error
      ? err.message
      : typeof err === 'string'
        ? err
        : ''

  const trimmed = raw.trim()
  if (!trimmed) return fallback

  if (err instanceof DOMException && err.name === 'AbortError') {
    return 'Сервер отвечает слишком долго. Попробуйте ещё раз через несколько секунд.'
  }

  if (TIMEOUT_ERROR_PATTERNS.some((re) => re.test(trimmed))) {
    return 'Сервер отвечает слишком долго. Попробуйте ещё раз через несколько секунд.'
  }

  if (NETWORK_ERROR_PATTERNS.some((re) => re.test(trimmed))) {
    return 'Нет связи с сервером. Проверьте подключение к интернету и попробуйте снова.'
  }

  if (INVALID_RESPONSE_PATTERNS.some((re) => re.test(trimmed))) {
    return 'Сервер временно недоступен (некорректный ответ). Попробуйте чуть позже.'
  }

  const httpMatch = /^HTTP\s+(\d{3})$/i.exec(trimmed)
  if (httpMatch) {
    return humanizeHttpStatus(Number(httpMatch[1]))
  }

  if (/invalid login credentials/i.test(trimmed)) {
    return 'Неверный email или пароль.'
  }
  if (/email not confirmed/i.test(trimmed)) {
    return 'Email ещё не подтверждён. Проверьте почту.'
  }
  if (/user already registered/i.test(trimmed)) {
    return 'Пользователь с таким email уже зарегистрирован.'
  }

  if (/[а-яА-ЯёЁ]/.test(trimmed)) {
    return trimmed
  }

  return fallback
}
