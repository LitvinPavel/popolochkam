import type { Note } from '@/types/note'
import type { PendingMutationItem, PendingQueueItem, StorageAdapter } from './StorageAdapter'

const KEY_QUEUE = 'popolochkam_queue_v1'
const KEY_NOTES = 'popolochkam_notes_v1'
const KEY_MUTATIONS = 'popolochkam_mutations_v1'
const KEY_META_PREFIX = 'popolochkam_meta_v1:'
const AUDIO_DIR = 'popolochkam/audio'
const DIRECTORY_DATA = 'DATA'

export interface CapacitorPreferencesPlugin {
  get(options: { key: string }): Promise<{ value: string | null }>
  set(options: { key: string; value: string }): Promise<void>
  remove(options: { key: string }): Promise<void>
}

export interface CapacitorFilesystemPlugin {
  writeFile(options: {
    path: string
    data: string
    directory?: string
    encoding?: string
    recursive?: boolean
  }): Promise<{ uri?: string }>
  readFile(options: {
    path: string
    directory?: string
    encoding?: string
  }): Promise<{ data: string | Blob }>
  deleteFile(options: { path: string; directory?: string }): Promise<void>
}

export interface CapacitorNetworkStatus {
  connected: boolean
  connectionType?: string
}

export interface CapacitorNetworkPlugin {
  getStatus(): Promise<CapacitorNetworkStatus>
  addListener(
    eventName: 'networkStatusChange',
    listenerFunc: (status: CapacitorNetworkStatus) => void
  ): Promise<{ remove: () => Promise<void> }>
}

interface CapacitorWindow extends Window {
  Capacitor?: {
    isNativePlatform?: () => boolean
    Plugins?: Record<string, unknown>
  }
}

export interface NativeStorageDependencies {
  preferences: CapacitorPreferencesPlugin
  filesystem: CapacitorFilesystemPlugin
}

export function isNativeCapacitorPlatform(): boolean {
  if (typeof window === 'undefined') return false
  const cap = (window as CapacitorWindow).Capacitor
  return Boolean(cap && typeof cap.isNativePlatform === 'function' && cap.isNativePlatform())
}

async function importCapacitorModule<T>(pkg: string): Promise<T | null> {
  try {
    return (await import(/* @vite-ignore */ pkg)) as T
  } catch {
    return null
  }
}

async function resolvePreferencesPlugin(): Promise<CapacitorPreferencesPlugin> {
  const mod = await importCapacitorModule<{ Preferences?: CapacitorPreferencesPlugin }>(
    '@capacitor/preferences'
  )
  if (mod?.Preferences) return mod.Preferences

  const winPlugin = (window as CapacitorWindow).Capacitor?.Plugins?.Preferences as
    | CapacitorPreferencesPlugin
    | undefined
  if (winPlugin) return winPlugin

  throw new Error('Capacitor Preferences plugin is not available')
}

async function resolveFilesystemPlugin(): Promise<CapacitorFilesystemPlugin> {
  const mod = await importCapacitorModule<{ Filesystem?: CapacitorFilesystemPlugin }>(
    '@capacitor/filesystem'
  )
  if (mod?.Filesystem) return mod.Filesystem

  const winPlugin = (window as CapacitorWindow).Capacitor?.Plugins?.Filesystem as
    | CapacitorFilesystemPlugin
    | undefined
  if (winPlugin) return winPlugin

  throw new Error('Capacitor Filesystem plugin is not available')
}

export async function subscribeCapacitorNetwork(
  onStatusChange: (connected: boolean) => void
): Promise<() => void> {
  const mod = await importCapacitorModule<{ Network?: CapacitorNetworkPlugin }>(
    '@capacitor/network'
  )
  const network =
    mod?.Network ??
    ((window as CapacitorWindow).Capacitor?.Plugins?.Network as
      | CapacitorNetworkPlugin
      | undefined)

  if (!network) {
    return () => {}
  }

  try {
    const initial = await network.getStatus()
    onStatusChange(Boolean(initial.connected))
  } catch {
    // Игнорируем ошибку начального чтения статуса сети
  }

  const handle = await network.addListener('networkStatusChange', (status) => {
    onStatusChange(Boolean(status.connected))
  })

  return () => {
    void handle.remove()
  }
}

function sanitizeKey(clientId: string): string {
  return clientId.replace(/[^a-zA-Z0-9._-]/g, '_').slice(0, 80) || 'audio'
}

function audioDataPath(clientId: string): string {
  return `${AUDIO_DIR}/${sanitizeKey(clientId)}.b64`
}

function audioMetaPath(clientId: string): string {
  return `${AUDIO_DIR}/${sanitizeKey(clientId)}.meta.json`
}

async function blobToBase64(blob: Blob): Promise<string> {
  const buffer = await blob.arrayBuffer()
  const bytes = new Uint8Array(buffer)
  let binary = ''
  const chunkSize = 0x8000
  for (let i = 0; i < bytes.length; i += chunkSize) {
    const slice = bytes.subarray(i, i + chunkSize)
    binary += String.fromCharCode(...slice)
  }
  return btoa(binary)
}

function base64ToBlob(base64: string, mimeType: string): Blob {
  const cleaned = base64.includes(',') ? base64.split(',').pop() ?? '' : base64
  const binary = atob(cleaned)
  const bytes = new Uint8Array(binary.length)
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i)
  }
  return new Blob([bytes], { type: mimeType || 'audio/webm' })
}

export class NativeStorageAdapter implements StorageAdapter {
  private readonly injectedDeps?: NativeStorageDependencies
  private depsPromise: Promise<NativeStorageDependencies> | null = null

  constructor(deps?: NativeStorageDependencies) {
    this.injectedDeps = deps
  }

  private async getDeps(): Promise<NativeStorageDependencies> {
    if (this.injectedDeps) return this.injectedDeps
    if (!this.depsPromise) {
      this.depsPromise = Promise.all([
        resolvePreferencesPlugin(),
        resolveFilesystemPlugin()
      ]).then(([preferences, filesystem]) => ({ preferences, filesystem }))
    }
    return this.depsPromise
  }

  private async readJson<T>(key: string, fallback: T): Promise<T> {
    const { preferences } = await this.getDeps()
    const { value } = await preferences.get({ key })
    if (!value) return fallback
    try {
      return JSON.parse(value) as T
    } catch {
      return fallback
    }
  }

  private async writeJson<T>(key: string, data: T): Promise<void> {
    const { preferences } = await this.getDeps()
    await preferences.set({ key, value: JSON.stringify(data) })
  }

  async enqueue(item: PendingQueueItem): Promise<void> {
    const list = await this.readJson<PendingQueueItem[]>(KEY_QUEUE, [])
    const serializable: PendingQueueItem = {
      ...item,
      blob: undefined
    }
    const next = list.filter((x) => x.client_id !== item.client_id)
    next.push(serializable)
    await this.writeJson(KEY_QUEUE, next)
  }

  async getQueue(): Promise<PendingQueueItem[]> {
    const list = await this.readJson<PendingQueueItem[]>(KEY_QUEUE, [])
    const sorted = [...list].sort(
      (a, b) => new Date(a.created_at).getTime() - new Date(b.created_at).getTime()
    )
    for (const item of sorted) {
      if (item.kind === 'audio' && !item.blob) {
        const audio = await this.getLocalAudio(item.client_id)
        if (audio) {
          item.blob = audio.blob
        }
      }
    }
    return sorted
  }

  async updateQueueItem(item: PendingQueueItem): Promise<void> {
    await this.enqueue(item)
  }

  async removeQueueItem(clientId: string): Promise<void> {
    const list = await this.readJson<PendingQueueItem[]>(KEY_QUEUE, [])
    const next = list.filter((x) => x.client_id !== clientId)
    await this.writeJson(KEY_QUEUE, next)
  }

  async getMutations(): Promise<PendingMutationItem[]> {
    const list = await this.readJson<PendingMutationItem[]>(KEY_MUTATIONS, [])
    return Array.isArray(list) ? list : []
  }

  async enqueueMutation(item: PendingMutationItem): Promise<void> {
    const list = await this.getMutations()
    const filtered =
      item.kind === 'toggle_action'
        ? list.filter(
            (m) =>
              !(
                m.kind === 'toggle_action' &&
                m.note_id === item.note_id &&
                m.action_id === item.action_id
              )
          )
        : list
    filtered.push({ ...item })
    await this.writeJson(KEY_MUTATIONS, filtered)
  }

  async updateMutation(item: PendingMutationItem): Promise<void> {
    const list = await this.getMutations()
    const next = list.map((m) => (m.id === item.id ? { ...item } : m))
    await this.writeJson(KEY_MUTATIONS, next)
  }

  async removeMutation(mutationId: string): Promise<void> {
    const list = await this.getMutations()
    const next = list.filter((m) => m.id !== mutationId)
    await this.writeJson(KEY_MUTATIONS, next)
  }

  async getCachedNotes(): Promise<Note[]> {
    const notes = await this.readJson<Note[]>(KEY_NOTES, [])
    return [...notes].sort(
      (a, b) => new Date(b.recorded_at).getTime() - new Date(a.recorded_at).getTime()
    )
  }

  async saveCachedNotes(notes: Note[]): Promise<void> {
    await this.writeJson(KEY_NOTES, notes)
  }

  async upsertCachedNote(note: Note): Promise<void> {
    const list = await this.getCachedNotes()
    const next = [note, ...list.filter((n) => n.id !== note.id && n.client_id !== note.client_id)]
    await this.saveCachedNotes(next)
  }

  async deleteCachedNote(noteId: string): Promise<void> {
    const list = await this.getCachedNotes()
    await this.saveCachedNotes(list.filter((n) => n.id !== noteId))
  }

  async saveLocalAudio(clientId: string, blob: Blob, mimeType: string): Promise<void> {
    const { filesystem } = await this.getDeps()
    const base64 = await blobToBase64(blob)
    await filesystem.writeFile({
      path: audioDataPath(clientId),
      data: base64,
      directory: DIRECTORY_DATA,
      encoding: 'utf8',
      recursive: true
    })
    await filesystem.writeFile({
      path: audioMetaPath(clientId),
      data: JSON.stringify({ mime_type: mimeType }),
      directory: DIRECTORY_DATA,
      encoding: 'utf8',
      recursive: true
    })
  }

  async getLocalAudio(clientId: string): Promise<{ blob: Blob; mime_type: string } | null> {
    const { filesystem } = await this.getDeps()
    try {
      const dataRes = await filesystem.readFile({
        path: audioDataPath(clientId),
        directory: DIRECTORY_DATA,
        encoding: 'utf8'
      })
      let mimeType = 'audio/webm'
      try {
        const metaRes = await filesystem.readFile({
          path: audioMetaPath(clientId),
          directory: DIRECTORY_DATA,
          encoding: 'utf8'
        })
        if (typeof metaRes.data === 'string') {
          const parsed = JSON.parse(metaRes.data) as { mime_type?: string }
          if (parsed.mime_type) mimeType = parsed.mime_type
        }
      } catch {
        // Используем mime_type по умолчанию
      }

      if (dataRes.data instanceof Blob) {
        return { blob: dataRes.data, mime_type: mimeType }
      }
      return { blob: base64ToBlob(dataRes.data, mimeType), mime_type: mimeType }
    } catch {
      return null
    }
  }

  async deleteLocalAudio(clientId: string): Promise<void> {
    const { filesystem } = await this.getDeps()
    await Promise.allSettled([
      filesystem.deleteFile({ path: audioDataPath(clientId), directory: DIRECTORY_DATA }),
      filesystem.deleteFile({ path: audioMetaPath(clientId), directory: DIRECTORY_DATA })
    ])
  }

  async getMeta<T = unknown>(key: string): Promise<T | null> {
    return this.readJson<T | null>(`${KEY_META_PREFIX}${key}`, null)
  }

  async setMeta<T = unknown>(key: string, value: T): Promise<void> {
    await this.writeJson(`${KEY_META_PREFIX}${key}`, value)
  }
}
