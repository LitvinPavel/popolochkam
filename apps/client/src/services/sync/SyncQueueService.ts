// src/services/sync/SyncQueueService.ts
import type { Note } from '@/types/note'
import type {
  PendingMutationItem,
  PendingQueueItem,
  StorageAdapter
} from '@/services/storage/StorageAdapter'
import { humanizeError } from '@/utils/errorMessages'

/**
 * Ошибка, полученная от сервера при попытке загрузить элемент очереди.
 * Содержит HTTP‑статус, позволяющий определить, является ли ошибка
 * постоянной (не будет повторяться) или временной (требует back‑off).
 */
export class SyncHttpError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'SyncHttpError'
    this.status = status
  }

  /**
   * 400, 401, 403, 413, 422 – считаются постоянными ошибками.
   * При них элемент сразу исключается из очереди.
   */
  get isPermanent(): boolean {
    return (
      this.status === 400 ||
      this.status === 401 ||
      this.status === 403 ||
      this.status === 413 ||
      this.status === 422
    )
  }
}

/** Интерфейс транспортного уровня – отвечает за реальную отправку данных */
export interface SyncTransport {
  uploadAudio(item: PendingQueueItem): Promise<Note>
  uploadText(item: PendingQueueItem): Promise<Note>
  applyMutation?(mutation: PendingMutationItem): Promise<Note>
}

/** Хуки, позволяющие UI реагировать на процесс синхронизации */
export interface SyncQueueHooks {
  onItemUploading?: (clientId: string) => void
  onItemSynced?: (clientId: string, serverNote: Note) => void
  onItemFailed?: (clientId: string, errorMessage: string, permanent: boolean) => void
  onMutationSynced?: (mutation: PendingMutationItem, serverNote: Note) => void
  onSyncStateChange?: (syncing: boolean) => void
}

/** Параметры создания очереди */
export interface SyncQueueOptions {
  baseDelayMs?: number
  maxDelayMs?: number
  now?: () => number
  /** Процент jitter‑a, добавляемый к вычисленному backoff (по‑умолчанию 0.2). */
  jitterRatio?: number
  /** Функция‑генератор случайных чисел, используется в тестах для детерминации. */
  random?: () => number
}

/**
 * Вычисление задержки повторной попытки с экспоненциальным backoff + jitter.
 * jitterRatio – доля (0‑1) от базовой задержки, добавляемая случайным образом.
 */
export function computeBackoffMs(
  attempts: number,
  baseDelayMs = 2000,
  maxDelayMs = 300_000,
  jitterRatio = 0,
  random?: () => number
): number {
  const power = Math.max(0, attempts - 1)
  const base = Math.min(maxDelayMs, baseDelayMs * 2 ** power)
  const rng = random ?? Math.random
  const jitter = rng() * jitterRatio * base
  return Math.round(base + jitter)
}

export class SyncQueueService {
  private readonly storage: StorageAdapter
  private readonly transport: SyncTransport
  private readonly hooks: SyncQueueHooks
  private readonly baseDelayMs: number
  private readonly maxDelayMs: number
  private readonly now: () => number
  private readonly jitterRatio: number
  private readonly random?: () => number

  private running = false
  private retryTimer: ReturnType<typeof setTimeout> | null = null

  // Флаги, позволяющие запланировать дополнительный flush во время текущего
  private pendingFlush = false
  private pendingForce = false

  constructor(
    storage: StorageAdapter,
    transport: SyncTransport,
    hooks: SyncQueueHooks = {},
    options: SyncQueueOptions = {}
  ) {
    this.storage = storage
    this.transport = transport
    this.hooks = hooks
    this.baseDelayMs = options.baseDelayMs ?? 2000
    this.maxDelayMs = options.maxDelayMs ?? 300_000
    this.now = options.now ?? (() => Date.now())
    this.jitterRatio = options.jitterRatio ?? 0
    this.random = options.random
  }

  get isRunning(): boolean {
    return this.running
  }

  /** Отменить запланированный таймер повторного запуска */
  clearScheduledRetry() {
    if (this.retryTimer !== null) {
      clearTimeout(this.retryTimer)
      this.retryTimer = null
    }
  }

  /**
   * Выполняет отправку всех элементов очереди.
   * Если вызов происходит, пока уже идёт загрузка, запоминает запрос
   * и выполнит его сразу после завершения текущего цикла.
   */
  async flush(force = false): Promise<void> {
    // Если уже работает – ставим флаг и выходим
    if (this.running) {
      this.pendingFlush = true
      this.pendingForce = this.pendingForce || force
      return
    }

    this.clearScheduledRetry()
    this.running = true
    this.hooks.onSyncStateChange?.(true)

    let earliestNextRetry: number | null = null

    try {
      const queue = await this.storage.getQueue()
      const currentTs = this.now()

      for (const item of queue) {
        if (item.permanent_error && !force) continue
        if (!force && item.next_retry_at > currentTs) {
          earliestNextRetry =
            earliestNextRetry === null
              ? item.next_retry_at
              : Math.min(earliestNextRetry, item.next_retry_at)
          continue
        }

        this.hooks.onItemUploading?.(item.client_id)

        try {
          const serverNote =
            item.kind === 'audio'
              ? await this.transport.uploadAudio(item)
              : await this.transport.uploadText(item)

          await this.storage.removeQueueItem(item.client_id)
          this.hooks.onItemSynced?.(item.client_id, serverNote)
        } catch (err) {
          const permanent = err instanceof SyncHttpError && err.isPermanent
          const message = humanizeError(err, 'Ошибка синхронизации с сервером')

          const nextAttempts = item.attempts + 1
          const delay = permanent
            ? 0
            : computeBackoffMs(nextAttempts, this.baseDelayMs, this.maxDelayMs, this.jitterRatio, this.random)
          const nextRetryAt = permanent ? Number.MAX_SAFE_INTEGER : this.now() + delay

          const updated: PendingQueueItem = {
            ...item,
            attempts: nextAttempts,
            next_retry_at: nextRetryAt,
            last_error: message,
            permanent_error: permanent
          }
          await this.storage.updateQueueItem(updated)
          this.hooks.onItemFailed?.(item.client_id, message, permanent)

          if (!permanent) {
            earliestNextRetry =
              earliestNextRetry === null
                ? nextRetryAt
                : Math.min(earliestNextRetry, nextRetryAt)
          }
        }
      }

      if (this.storage.getMutations && this.transport.applyMutation) {
        const mutations = await this.storage.getMutations()
        for (const mut of mutations) {
          if (mut.permanent_error && !force) continue
          if (!force && mut.next_retry_at > currentTs) {
            earliestNextRetry =
              earliestNextRetry === null
                ? mut.next_retry_at
                : Math.min(earliestNextRetry, mut.next_retry_at)
            continue
          }
          try {
            const serverNote = await this.transport.applyMutation(mut)
            await this.storage.removeMutation?.(mut.id)
            this.hooks.onMutationSynced?.(mut, serverNote)
          } catch (err) {
            const permanent = err instanceof SyncHttpError && err.isPermanent
            const message = humanizeError(err, 'Ошибка синхронизации действия')
            const nextAttempts = mut.attempts + 1
            const delay = permanent
              ? 0
              : computeBackoffMs(nextAttempts, this.baseDelayMs, this.maxDelayMs, this.jitterRatio, this.random)
            const nextRetryAt = permanent ? Number.MAX_SAFE_INTEGER : this.now() + delay
            const updatedMut: PendingMutationItem = {
              ...mut,
              attempts: nextAttempts,
              next_retry_at: nextRetryAt,
              last_error: message,
              permanent_error: permanent
            }
            await this.storage.updateMutation?.(updatedMut)
            if (!permanent) {
              earliestNextRetry =
                earliestNextRetry === null
                  ? nextRetryAt
                  : Math.min(earliestNextRetry, nextRetryAt)
            }
          }
        }
      }
    } finally {
      this.running = false
      this.hooks.onSyncStateChange?.(false)

      // Если в процессе работы был запрос на дополнительный flush – выполняем его сейчас
      if (this.pendingFlush) {
        const nextForce = this.pendingForce
        this.pendingFlush = false
        this.pendingForce = false
        void this.flush(nextForce)
      }
    }

    if (earliestNextRetry !== null) {
      const waitMs = Math.max(250, earliestNextRetry - this.now())
      this.retryTimer = setTimeout(() => {
        void this.flush(false)
      }, waitMs)
    }
  }
}
