/**
 * Dedicated IndexedDB layer for Second Brain (/brain):
 * 1. link_cache: parsed page cache keyed by (thread_id + url) with TTL & thread cleanup
 * 2. outbox: draft / retry buffer for failed or pending messages (text + links + media blobs)
 * 3. spaces_cache: offline cache for brain_spaces metadata/templates
 */

const BRAIN_DB_NAME = 'popolochkam-brain-db'
const BRAIN_DB_VERSION = 1

export const STORE_LINK_CACHE = 'link_cache'
export const STORE_OUTBOX = 'outbox'
export const STORE_SPACES_CACHE = 'spaces_cache'

export const DEFAULT_LINK_TTL_MS = 24 * 60 * 60 * 1000 // 24h
export const DEFAULT_OUTBOX_TTL_MS = 48 * 60 * 60 * 1000 // 48h
export const MAX_OUTBOX_ITEMS = 50
export const MAX_OUTBOX_BYTES = 25 * 1024 * 1024 // 25 MB

export type LinkSource = 'hh_api' | 'httpx_extractor' | 'external_reader' | 'client_manual' | string

export interface CachedLinkEntry {
  id: string // `${thread_id}::${normalized_url}`
  thread_id: string
  url: string
  title: string
  markdown: string
  source: LinkSource
  char_count: number
  fetched_at: string
  expires_at: number
}

export interface OutboxAttachmentRecord {
  filename: string
  mime_type: string
  size: number
  blob: Blob
}

export interface OutboxLinkRecord {
  url: string
  title: string
  markdown: string
  source: LinkSource
}

export type OutboxStatus = 'pending' | 'failed' | 'sent'

export interface OutboxItem {
  id: string
  thread_id: string
  text: string
  links: OutboxLinkRecord[]
  attachments: OutboxAttachmentRecord[]
  use_notes_context: boolean
  status: OutboxStatus
  error_message: string | null
  approx_bytes: number
  created_at: number
  updated_at: number
  expires_at: number
}

export interface CachedSpaceRecord {
  id: string
  name: string
  description: string
  system_prompt: string
  pinned_doc_ids: string[]
  rag_scopes: string[]
  model_override?: string | null
  flags: Record<string, unknown>
  thread_count: number
  cached_at: number
}

function reqToPromise<T>(request: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error ?? new Error('IndexedDB request failed'))
  })
}

function txDone(tx: IDBTransaction): Promise<void> {
  return new Promise((resolve, reject) => {
    tx.oncomplete = () => resolve()
    tx.onerror = () => reject(tx.error ?? new Error('IndexedDB transaction failed'))
    tx.onabort = () => reject(tx.error ?? new Error('IndexedDB transaction aborted'))
  })
}

export function normalizeCacheUrl(rawUrl: string): string {
  const trimmed = (rawUrl || '').trim()
  if (!trimmed) return ''
  const withProto = /^https?:\/\//i.test(trimmed) ? trimmed : `https://${trimmed}`
  try {
    const parsed = new URL(withProto)
    parsed.hash = ''
    return parsed.toString().replace(/\/+$/, '')
  } catch {
    return trimmed.replace(/\/+$/, '')
  }
}

export function makeLinkCacheKey(threadId: string, url: string): string {
  return `${threadId}::${normalizeCacheUrl(url)}`
}

export class BrainIndexedDb {
  private readonly dbName: string
  private dbPromise: Promise<IDBDatabase> | null = null

  constructor(dbName = BRAIN_DB_NAME) {
    this.dbName = dbName
  }

  private openDb(): Promise<IDBDatabase> {
    if (this.dbPromise) return this.dbPromise
    this.dbPromise = new Promise((resolve, reject) => {
      const req = indexedDB.open(this.dbName, BRAIN_DB_VERSION)
      req.onupgradeneeded = () => {
        const db = req.result
        if (!db.objectStoreNames.contains(STORE_LINK_CACHE)) {
          const store = db.createObjectStore(STORE_LINK_CACHE, { keyPath: 'id' })
          store.createIndex('by_thread', 'thread_id', { unique: false })
          store.createIndex('by_expires', 'expires_at', { unique: false })
        }
        if (!db.objectStoreNames.contains(STORE_OUTBOX)) {
          const store = db.createObjectStore(STORE_OUTBOX, { keyPath: 'id' })
          store.createIndex('by_thread', 'thread_id', { unique: false })
          store.createIndex('by_status', 'status', { unique: false })
        }
        if (!db.objectStoreNames.contains(STORE_SPACES_CACHE)) {
          db.createObjectStore(STORE_SPACES_CACHE, { keyPath: 'id' })
        }
      }
      req.onsuccess = () => resolve(req.result)
      req.onerror = () => {
        this.dbPromise = null
        reject(req.error ?? new Error('Не удалось открыть IndexedDB для Second Brain'))
      }
    })
    return this.dbPromise
  }

  // ---------------------------------------------------------------------------
  // Link Cache (thread_id + url, TTL)
  // ---------------------------------------------------------------------------

  async getCachedLink(threadId: string, url: string, now = Date.now()): Promise<CachedLinkEntry | null> {
    const db = await this.openDb()
    const key = makeLinkCacheKey(threadId, url)
    const tx = db.transaction(STORE_LINK_CACHE, 'readwrite')
    const store = tx.objectStore(STORE_LINK_CACHE)
    const entry = await reqToPromise<CachedLinkEntry | undefined>(store.get(key))
    if (!entry) {
      await txDone(tx)
      return null
    }
    if (entry.expires_at <= now) {
      store.delete(key)
      await txDone(tx)
      return null
    }
    await txDone(tx)
    return entry
  }

  async putCachedLink(
    entry: Omit<CachedLinkEntry, 'id' | 'expires_at'> & { ttlMs?: number },
    now = Date.now()
  ): Promise<CachedLinkEntry> {
    const normalizedUrl = normalizeCacheUrl(entry.url)
    const record: CachedLinkEntry = {
      id: makeLinkCacheKey(entry.thread_id, normalizedUrl),
      thread_id: entry.thread_id,
      url: normalizedUrl,
      title: entry.title,
      markdown: entry.markdown,
      source: entry.source,
      char_count: entry.char_count,
      fetched_at: entry.fetched_at,
      expires_at: now + (entry.ttlMs ?? DEFAULT_LINK_TTL_MS)
    }
    const db = await this.openDb()
    const tx = db.transaction(STORE_LINK_CACHE, 'readwrite')
    tx.objectStore(STORE_LINK_CACHE).put(record)
    await txDone(tx)
    return record
  }

  async deleteCachedLink(threadId: string, url: string): Promise<void> {
    const db = await this.openDb()
    const tx = db.transaction(STORE_LINK_CACHE, 'readwrite')
    tx.objectStore(STORE_LINK_CACHE).delete(makeLinkCacheKey(threadId, url))
    await txDone(tx)
  }

  async deleteLinkCacheByThread(threadId: string): Promise<void> {
    const db = await this.openDb()
    const tx = db.transaction(STORE_LINK_CACHE, 'readwrite')
    const store = tx.objectStore(STORE_LINK_CACHE)
    const idx = store.index('by_thread')
    const keys = await reqToPromise<IDBValidKey[]>(idx.getAllKeys(threadId))
    for (const k of keys) {
      store.delete(k)
    }
    await txDone(tx)
  }

  async pruneExpiredLinks(now = Date.now()): Promise<number> {
    const db = await this.openDb()
    const tx = db.transaction(STORE_LINK_CACHE, 'readwrite')
    const store = tx.objectStore(STORE_LINK_CACHE)
    const all = await reqToPromise<CachedLinkEntry[]>(store.getAll())
    let deleted = 0
    for (const item of all) {
      if (item.expires_at <= now) {
        store.delete(item.id)
        deleted += 1
      }
    }
    await txDone(tx)
    return deleted
  }

  async clearAllLinkCache(): Promise<void> {
    const db = await this.openDb()
    const tx = db.transaction(STORE_LINK_CACHE, 'readwrite')
    tx.objectStore(STORE_LINK_CACHE).clear()
    await txDone(tx)
  }

  // ---------------------------------------------------------------------------
  // Outbox / Draft & Retry Buffer
  // ---------------------------------------------------------------------------

  async saveOutboxItem(
    params: {
      id?: string
      thread_id: string
      text: string
      links?: OutboxLinkRecord[]
      attachments?: OutboxAttachmentRecord[]
      use_notes_context?: boolean
      status?: OutboxStatus
      error_message?: string | null
      ttlMs?: number
    },
    now = Date.now()
  ): Promise<OutboxItem> {
    const links: OutboxLinkRecord[] = (params.links ?? []).map((l) => ({
      url: l.url,
      title: l.title,
      markdown: l.markdown,
      source: l.source
    }))
    const attachments: OutboxAttachmentRecord[] = (params.attachments ?? []).map((a) => ({
      filename: a.filename,
      mime_type: a.mime_type,
      size: a.size,
      blob: a.blob
    }))
    const linksBytes = links.reduce((sum, l) => sum + l.url.length + l.title.length + l.markdown.length, 0)
    const attBytes = attachments.reduce((sum, a) => sum + (a.size || a.blob.size || 0), 0)
    const approxBytes = params.text.length + linksBytes + attBytes

    const id = params.id ?? `${params.thread_id}::${now}-${Math.random().toString(36).slice(2, 8)}`
    const record: OutboxItem = {
      id,
      thread_id: params.thread_id,
      text: params.text,
      links,
      attachments,
      use_notes_context: params.use_notes_context ?? true,
      status: params.status ?? 'pending',
      error_message: params.error_message ?? null,
      approx_bytes: approxBytes,
      created_at: now,
      updated_at: now,
      expires_at: now + (params.ttlMs ?? DEFAULT_OUTBOX_TTL_MS)
    }
    const db = await this.openDb()
    const tx = db.transaction(STORE_OUTBOX, 'readwrite')
    tx.objectStore(STORE_OUTBOX).put(record)
    await txDone(tx)
    await this.pruneOutbox(now)
    return record
  }

  async markOutboxFailed(id: string, errorMessage: string, now = Date.now()): Promise<OutboxItem | null> {
    const db = await this.openDb()
    const tx = db.transaction(STORE_OUTBOX, 'readwrite')
    const store = tx.objectStore(STORE_OUTBOX)
    const existing = await reqToPromise<OutboxItem | undefined>(store.get(id))
    if (!existing) {
      await txDone(tx)
      return null
    }
    const updated: OutboxItem = {
      ...existing,
      status: 'failed',
      error_message: errorMessage,
      updated_at: now
    }
    store.put(updated)
    await txDone(tx)
    return updated
  }

  async markOutboxSentAndClean(id: string): Promise<void> {
    const db = await this.openDb()
    const tx = db.transaction(STORE_OUTBOX, 'readwrite')
    const store = tx.objectStore(STORE_OUTBOX)
    const existing = await reqToPromise<OutboxItem | undefined>(store.get(id))
    if (existing) {
      store.put({ ...existing, status: 'sent', error_message: null, updated_at: Date.now() })
      store.delete(id)
    }
    await txDone(tx)
  }

  async getOutboxForThread(threadId: string, now = Date.now()): Promise<OutboxItem[]> {
    const db = await this.openDb()
    const tx = db.transaction(STORE_OUTBOX, 'readwrite')
    const store = tx.objectStore(STORE_OUTBOX)
    const idx = store.index('by_thread')
    const items = await reqToPromise<OutboxItem[]>(idx.getAll(threadId))
    const valid: OutboxItem[] = []
    for (const item of items) {
      if (item.expires_at <= now || item.status === 'sent') {
        store.delete(item.id)
      } else {
        valid.push(item)
      }
    }
    await txDone(tx)
    return valid.sort((a, b) => a.created_at - b.created_at)
  }

  async deleteOutboxItem(id: string): Promise<void> {
    const db = await this.openDb()
    const tx = db.transaction(STORE_OUTBOX, 'readwrite')
    tx.objectStore(STORE_OUTBOX).delete(id)
    await txDone(tx)
  }

  async deleteOutboxByThread(threadId: string): Promise<void> {
    const db = await this.openDb()
    const tx = db.transaction(STORE_OUTBOX, 'readwrite')
    const store = tx.objectStore(STORE_OUTBOX)
    const idx = store.index('by_thread')
    const keys = await reqToPromise<IDBValidKey[]>(idx.getAllKeys(threadId))
    for (const k of keys) {
      store.delete(k)
    }
    await txDone(tx)
  }

  async pruneOutbox(now = Date.now(), maxItems = MAX_OUTBOX_ITEMS, maxBytes = MAX_OUTBOX_BYTES): Promise<number> {
    const db = await this.openDb()
    const tx = db.transaction(STORE_OUTBOX, 'readwrite')
    const store = tx.objectStore(STORE_OUTBOX)
    const all = await reqToPromise<OutboxItem[]>(store.getAll())
    let deleted = 0
    const survivors: OutboxItem[] = []
    for (const item of all) {
      if (item.expires_at <= now || item.status === 'sent') {
        store.delete(item.id)
        deleted += 1
      } else {
        survivors.push(item)
      }
    }
    survivors.sort((a, b) => b.updated_at - a.updated_at)
    let totalBytes = 0
    for (let i = 0; i < survivors.length; i += 1) {
      const item = survivors[i]
      totalBytes += item.approx_bytes || 0
      if (i >= maxItems || totalBytes > maxBytes) {
        store.delete(item.id)
        deleted += 1
      }
    }
    await txDone(tx)
    return deleted
  }

  // ---------------------------------------------------------------------------
  // Spaces Cache (offline metadata)
  // ---------------------------------------------------------------------------

  async saveSpacesCache(spaces: Omit<CachedSpaceRecord, 'cached_at'>[]): Promise<void> {
    const now = Date.now()
    const db = await this.openDb()
    const tx = db.transaction(STORE_SPACES_CACHE, 'readwrite')
    const store = tx.objectStore(STORE_SPACES_CACHE)
    store.clear()
    for (const sp of spaces) {
      store.put({
        id: sp.id,
        name: sp.name,
        description: sp.description,
        system_prompt: sp.system_prompt,
        pinned_doc_ids: [...(sp.pinned_doc_ids || [])],
        rag_scopes: [...(sp.rag_scopes || [])],
        model_override: sp.model_override ?? null,
        flags: { ...(sp.flags || {}) },
        thread_count: sp.thread_count,
        cached_at: now
      } satisfies CachedSpaceRecord)
    }
    await txDone(tx)
  }

  async getSpacesCache(): Promise<CachedSpaceRecord[]> {
    const db = await this.openDb()
    const tx = db.transaction(STORE_SPACES_CACHE, 'readonly')
    const all = await reqToPromise<CachedSpaceRecord[]>(tx.objectStore(STORE_SPACES_CACHE).getAll())
    await txDone(tx)
    return all
  }
}

export const brainDb = new BrainIndexedDb()
