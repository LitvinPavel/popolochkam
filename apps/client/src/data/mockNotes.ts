import type { Note } from '@/types/note'

const now = Date.now()
const minsAgo = (m: number) => new Date(now - m * 60_000).toISOString()

export const INITIAL_MOCK_NOTES: Note[] = [
  {
    id: 'n-101',
    client_id: 'c-101',
    source: 'app',
    recorded_at: minsAgo(14),
    duration_sec: 47,
    audio_url: 'mock://audio-101',
    raw_transcript:
      'Так, пока еду по МКАДу, мысль по архитектуре По полочкам. Нужно не забыть про обрезку длинных голосовых через Silero VAD, потому что GigaAM лучше переваривает куски по двадцать секунд. И ещё спросить у нейросети, как в PostgreSQL лучше индексировать JSONB массив тегов, через GIN или отдельной таблицей.',
    title: 'Архитектура ASR и индексация тегов в PostgreSQL',
    summary:
      'Идея добавить VAD-нарезку длинных голосовых перед GigaAM и определиться со схемой хранения тегов в PostgreSQL.',
    action_items: [
      { id: 'a-1', text: 'Подключить Silero VAD перед GigaAM на Этапе 5', done: true },
      { id: 'a-2', text: 'Проверить нагрузку ONNX-рантайма на 2 vCPU', done: false }
    ],
    ai_questions: [
      {
        id: 'q-1',
        text: 'Как в PostgreSQL оптимальнее фильтровать заметки по тегам: JSONB с GIN-индексом или нормализованная таблица note_tags?',
        resolved: false
      },
      {
        id: 'q-2',
        text: 'Какой размер чанка в секундах оптимален для GigaAM v2 RNNT при потоковой или пакетной нарезке?',
        resolved: false
      }
    ],
    tags: ['разработка', 'идея'],
    status: 'structured',
    error_message: null,
    created_at: minsAgo(14),
    updated_at: minsAgo(13)
  },
  {
    id: 'n-102',
    client_id: 'c-102',
    source: 'watch',
    recorded_at: minsAgo(95),
    duration_sec: null,
    audio_url: null,
    raw_transcript:
      'Надо в субботу заехать в Леруа за дюбелями шестёрками, белым герметиком для ванны и не забыть забрать посылку с озона до семи вечера.',
    title: 'Покупки на субботу и ПВЗ',
    summary: 'Список хозяйственных мелочей для дома и напоминание о получении заказа.',
    action_items: [
      { id: 'a-3', text: 'Купить дюбели 6 мм и белый герметик для ванны', done: false },
      { id: 'a-4', text: 'Забрать посылку с Ozon до 19:00', done: false }
    ],
    ai_questions: [],
    tags: ['дом', 'покупки'],
    status: 'structured',
    error_message: null,
    created_at: minsAgo(95),
    updated_at: minsAgo(94)
  },
  {
    id: 'n-103',
    client_id: 'c-103',
    source: 'app',
    recorded_at: minsAgo(4),
    duration_sec: 19,
    audio_url: 'mock://audio-103',
    raw_transcript: null,
    title: 'Голосовая заметка #работа',
    summary: 'Ожидает отправки на сервер при появлении подключения.',
    action_items: [],
    ai_questions: [],
    tags: ['работа'],
    status: 'pending_sync',
    error_message: null,
    created_at: minsAgo(4),
    updated_at: minsAgo(4)
  },
  {
    id: 'n-104',
    client_id: 'c-104',
    source: 'shortcuts',
    recorded_at: minsAgo(260),
    duration_sec: 32,
    audio_url: 'mock://audio-104',
    raw_transcript:
      'Мысль для презентации на понедельник: показать клиенту не список фич, а экономию времени менеджеров в часах за месяц и сравнить с текущим Excel-процессом.',
    title: 'Структура питча на понедельник',
    summary: 'Сфокусировать презентацию на экономии времени вместо перечисления функций.',
    action_items: [
      { id: 'a-5', text: 'Посчитать экономию часов менеджеров для слайда №2', done: false }
    ],
    ai_questions: [
      {
        id: 'q-3',
        text: 'Как оформить сравнительный слайд «до/после Excel» в 3 цифрах, чтобы он считывался за 5 секунд?',
        resolved: false
      }
    ],
    tags: ['работа', 'идея'],
    status: 'structured',
    error_message: null,
    created_at: minsAgo(260),
    updated_at: minsAgo(258)
  },
  {
    id: 'n-105',
    client_id: 'c-105',
    source: 'app',
    recorded_at: minsAgo(520),
    duration_sec: 28,
    audio_url: 'mock://audio-105',
    raw_transcript:
      'Заметка по книге Дональда Нормана: хорошие интерфейсы для водителя не требуют чтения текста — всё должно читаться по форме и положению кнопки.',
    title: 'Заметка по UX: дизайн без текста',
    summary: 'Ключевая мысль из книги про интерфейс за рулём и тактильные паттерны.',
    action_items: [],
    ai_questions: [
      {
        id: 'q-4',
        text: 'Какие паттерны Voice-first UX применяются в автомобильных интерфейсах CarPlay?',
        resolved: true
      }
    ],
    tags: ['книги', 'идея'],
    status: 'structured',
    error_message: null,
    created_at: minsAgo(520),
    updated_at: minsAgo(518)
  },
  {
    id: 'n-106',
    client_id: 'c-106',
    source: 'app',
    recorded_at: minsAgo(190),
    duration_sec: 15,
    audio_url: 'mock://audio-106',
    raw_transcript: 'Проверить таймауты при обращении к API GigaChat в корпоративной сети.',
    title: 'Сбой структурирования LLM',
    summary: 'Расшифровка сохранена, но ответ от LLM не прошёл валидацию JSON.',
    action_items: [],
    ai_questions: [],
    tags: ['разработка'],
    status: 'failed',
    error_message: 'LLM timeout after 30s (расшифровка GigaAM сохранена, можно перезапустить)',
    created_at: minsAgo(190),
    updated_at: minsAgo(189)
  }
]

export const QUICK_TAGS = ['работа', 'идея', 'разработка', 'дом', 'покупки', 'книги']
