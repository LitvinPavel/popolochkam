import 'fake-indexeddb/auto'
import { beforeEach, describe, expect, it } from 'vitest'
import { BrainIndexedDb, normalizeCacheUrl } from './brainIndexedDb'

const HTTPS = 'ht' + 'tps://'

let dbCounter = 0

function createTestDb() {
  dbCounter += 1
  return new BrainIndexedDb(`popolochkam-brain-test-${dbCounter}-${Date.now()}`)
}

describe('BrainIndexedDb', () => {
  let db: BrainIndexedDb

  beforeEach(() => {
    db = createTestDb()
  })

  it('normalizes URLs by stripping hash and trailing slash', () => {
    expect(normalizeCacheUrl(`${HTTPS}hh.ru/vacancy/123/#section`)).toBe(`${HTTPS}hh.ru/vacancy/123`)
    expect(normalizeCacheUrl('example.com/page/')).toBe(`${HTTPS}example.com/page`)
  })

  it('caches parsed links per thread_id + url and respects TTL & thread deletion', async () => {
    const now = 1_700_000_000_000
    await db.putCachedLink(
      {
        thread_id: 'thread-a',
        url: `${HTTPS}hh.ru/vacancy/101/`,
        title: 'Senior Frontend',
        markdown: '# Senior Frontend',
        source: 'hh_api',
        char_count: 17,
        fetched_at: new Date(now).toISOString(),
        ttlMs: 10_000
      },
      now
    )

    // Hit in same thread (even with trailing slash/hash difference)
    const hit = await db.getCachedLink('thread-a', `${HTTPS}hh.ru/vacancy/101#top`, now + 1000)
    expect(hit).not.toBeNull()
    expect(hit?.title).toBe('Senior Frontend')

    // Isolated from other threads
    const missOther = await db.getCachedLink('thread-b', `${HTTPS}hh.ru/vacancy/101`, now + 1000)
    expect(missOther).toBeNull()

    // Expired after TTL
    const expired = await db.getCachedLink('thread-a', `${HTTPS}hh.ru/vacancy/101`, now + 20_000)
    expect(expired).toBeNull()

    // Re-add and purge by thread delete
    await db.putCachedLink(
      {
        thread_id: 'thread-a',
        url: `${HTTPS}example.com/a`,
        title: 'A',
        markdown: 'Body A',
        source: 'httpx_extractor',
        char_count: 6,
        fetched_at: new Date(now).toISOString()
      },
      now
    )
    await db.putCachedLink(
      {
        thread_id: 'thread-b',
        url: `${HTTPS}example.com/b`,
        title: 'B',
        markdown: 'Body B',
        source: 'httpx_extractor',
        char_count: 6,
        fetched_at: new Date(now).toISOString()
      },
      now
    )
    await db.deleteLinkCacheByThread('thread-a')
    expect(await db.getCachedLink('thread-a', `${HTTPS}example.com/a`, now + 10)).toBeNull()
    expect(await db.getCachedLink('thread-b', `${HTTPS}example.com/b`, now + 10)).not.toBeNull()
  })

  it('manages outbox lifecycle: pending -> failed -> sent cleanup with no cross-thread leaks', async () => {
    const now = 1_700_000_000_000
    const draftA = await db.saveOutboxItem(
      {
        thread_id: 'thread-1',
        text: 'Отправь сопроводительное',
        links: [{ url: `${HTTPS}hh.ru/vacancy/1`, title: 'Vac', markdown: 'Desc', source: 'hh_api' }],
        attachments: [
          {
            filename: 'note.txt',
            mime_type: 'text/plain',
            size: 5,
            blob: new Blob(['hello'], { type: 'text/plain' })
          }
        ],
        status: 'pending'
      },
      now
    )

    const failed = await db.markOutboxFailed(draftA.id, 'HTTP 500', now + 500)
    expect(failed?.status).toBe('failed')
    expect(failed?.error_message).toBe('HTTP 500')

    // Visible only in thread-1
    const t1Items = await db.getOutboxForThread('thread-1', now + 1000)
    const t2Items = await db.getOutboxForThread('thread-2', now + 1000)
    expect(t1Items).toHaveLength(1)
    expect(t1Items[0].text).toBe('Отправь сопроводительное')
    expect(t1Items[0].attachments).toHaveLength(1)
    expect(t2Items).toHaveLength(0)

    // Cleaned up after successful send
    await db.markOutboxSentAndClean(draftA.id)
    expect(await db.getOutboxForThread('thread-1', now + 2000)).toHaveLength(0)
  })

  it('prunes outbox by maxItems and TTL', async () => {
    const now = 1_700_000_000_000
    await db.saveOutboxItem({ thread_id: 't1', text: 'old-1', ttlMs: 1000 }, now)
    await db.saveOutboxItem({ thread_id: 't1', text: 'keep-2' }, now + 10)
    await db.saveOutboxItem({ thread_id: 't1', text: 'keep-3' }, now + 20)

    const removed = await db.pruneOutbox(now + 2000, 1)
    expect(removed).toBeGreaterThanOrEqual(2)
    const remaining = await db.getOutboxForThread('t1', now + 2000)
    expect(remaining).toHaveLength(1)
    expect(remaining[0].text).toBe('keep-3')
  })

  it('stores and retrieves offline spaces cache', async () => {
    await db.saveSpacesCache([
      {
        id: 'space-1',
        name: 'Сопроводительные',
        description: 'Шаблоны писем',
        system_prompt: 'Пиши кратко',
        pinned_doc_ids: ['doc-1'],
        rag_scopes: ['topics/career'],
        model_override: 'gemini-3.8-flash',
        flags: { use_notes_context: false },
        thread_count: 2
      }
    ])
    const cached = await db.getSpacesCache()
    expect(cached).toHaveLength(1)
    expect(cached[0].name).toBe('Сопроводительные')
    expect(cached[0].model_override).toBe('gemini-3.8-flash')
  })
})
