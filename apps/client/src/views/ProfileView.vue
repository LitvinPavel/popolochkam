<script setup lang="ts">
import { computed, onMounted, ref, shallowRef } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  Bell,
  Calendar,
  Check,
  ChevronDown,
  ChevronUp,
  Copy,
  Download,
  ExternalLink,
  FileText,
  HelpCircle,
  Link2,
  Loader2,
  LogOut,
  Menu,
  MessageCircle,
  Moon,
  Plus,
  RefreshCw,
  Smartphone,
  Sparkles,
  Sun,
  Trash2,
  User,
  Users
} from 'lucide-vue-next'
import FaqAssistant from '@/components/common/FaqAssistant.vue'
import SyncBadge from '@/components/common/SyncBadge.vue'
import { useApkUpdate } from '@/composables/useApkUpdate'
import { usePwaUpdate } from '@/composables/usePwaUpdate'
import { useSettingsDrawer } from '@/composables/useSettingsDrawer'
import { useTheme } from '@/composables/useTheme'
import { useToast } from '@/composables/useToast'
import {
  dispatchSystemNotification,
  getSystemNotificationPermission,
  isSystemNotificationsEnabled,
  isSystemNotificationsSupported,
  requestSystemNotificationPermission,
  setSystemNotificationsEnabled,
  type SystemNotificationPermission
} from '@/services/notifications/LocalNotificationService'
import {
  ApiSyncTransport,
  type TelegramIntegrationStatus
} from '@/services/sync/ApiSyncTransport'
import { noteToMarkdown } from '@/utils/formatters'
import { useAuthStore } from '@/stores/authStore'
import { useNotesStore } from '@/stores/notesStore'
import { useSpacesStore } from '@/stores/spacesStore'

type SettingsSection = 'profile' | 'spaces' | 'ai' | 'faq'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()
const notesStore = useNotesStore()
const spacesStore = useSpacesStore()
const toast = useToast()
const { theme, setTheme } = useTheme()
const { isUpdating, applyUpdateAndClearCache } = usePwaUpdate()
const {
  currentAppVersion,
  hasApkUpdate,
  checkingApkUpdate,
  apkFileAvailable,
  latestApkVersion,
  latestApkUrl,
  resolveAbsoluteApkUrl,
  checkApkFileAvailability,
  checkForApkUpdate,
  startApkUpdate
} = useApkUpdate()
const { open: openSettingsDrawer } = useSettingsDrawer()

const activeSection = computed<SettingsSection>(() => {
  const raw = String(route.params.section || 'profile')
  if (raw === 'spaces' || raw === 'ai' || raw === 'faq') {
    return raw
  }
  return 'profile'
})

const sectionMeta = computed(() => {
  switch (activeSection.value) {
    case 'spaces':
      return { title: 'Общие пространства', icon: Users }
    case 'ai':
      return { title: 'Инструкции для AI', icon: Sparkles }
    case 'faq':
      return { title: 'Помощь и FAQ', icon: HelpCircle }
    default:
      return { title: 'Профиль', icon: User }
  }
})

const instructions = shallowRef('')
const enabled = shallowRef(true)
const initialInstructions = shallowRef('')
const initialEnabled = shallowRef(true)
const loading = shallowRef(false)
const loadFailed = shallowRef(false)
const saving = shallowRef(false)
const savedOk = shallowRef(false)
const errorText = shallowRef<string | null>(null)

const newSpaceName = shallowRef('')
const newSpaceHint = shallowRef('')
const creatingSpace = shallowRef(false)
const expandedSpaceId = shallowRef<string | null>(null)
const inviteUrls = ref<Record<string, string>>({})
const busySpaceAction = ref<Record<string, boolean>>({})

interface UserContextItemDto {
  id: string
  category: string
  title: string
  summary: string
  keywords: string[]
  updated_at: string
}

const contextItems = ref<UserContextItemDto[]>([])
const contextLoading = shallowRef(false)
const contextBusy = shallowRef(false)

function contextCategoryLabel(category: string): string {
  switch (category) {
    case 'project':
      return 'Проект'
    case 'person':
      return 'Человек'
    case 'term':
      return 'Термин'
    case 'preference':
      return 'Предпочтение'
    default:
      return 'Тема'
  }
}

async function loadUserContext() {
  const transport = createTransport()
  if (!transport) return
  contextLoading.value = true
  try {
    contextItems.value = await transport.listUserContext()
  } catch {
    // non-fatal
  } finally {
    contextLoading.value = false
  }
}

async function handleDeleteContextItem(itemId: string) {
  const transport = createTransport()
  if (!transport || contextBusy.value) return
  contextBusy.value = true
  try {
    await transport.deleteUserContextItem(itemId)
    contextItems.value = contextItems.value.filter((item) => item.id !== itemId)
    toast.info('Запись удалена из памяти')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : 'Не удалось удалить запись')
  } finally {
    contextBusy.value = false
  }
}

async function handleClearContext() {
  const transport = createTransport()
  if (!transport || contextBusy.value || contextItems.value.length === 0) return
  contextBusy.value = true
  try {
    await transport.clearUserContext()
    contextItems.value = []
    toast.info('Накопленный контекст очищен')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : 'Не удалось очистить контекст')
  } finally {
    contextBusy.value = false
  }
}

const isDirty = computed(
  () =>
    instructions.value.trim() !== initialInstructions.value ||
    enabled.value !== initialEnabled.value
)

const LOCAL_PROFILE_KEY = 'popolochkam_ai_profile_v1'

function createTransport(): ApiSyncTransport | null {
  const baseUrl = (
    import.meta.env.VITE_API_BASE_URL || (import.meta.env.PROD ? '/api' : '')
  ).trim()
  if (!baseUrl) return null
  return new ApiSyncTransport({
    baseUrl,
    token: import.meta.env.VITE_API_TOKEN ?? '',
    getToken: () => authStore.getValidAccessToken()
  })
}

async function loadProfile() {
  errorText.value = null
  loadFailed.value = false
  const transport = createTransport()
  if (!transport) {
    try {
      const raw = localStorage.getItem(LOCAL_PROFILE_KEY)
      if (raw) {
        const parsed = JSON.parse(raw) as { ai_instructions?: string; ai_instructions_enabled?: boolean }
        instructions.value = parsed.ai_instructions ?? ''
        enabled.value = parsed.ai_instructions_enabled ?? true
        initialInstructions.value = instructions.value.trim()
        initialEnabled.value = enabled.value
      }
    } catch {
      // ignore local storage error
    }
    return
  }

  loading.value = true
  try {
    const profile = await transport.getProfile()
    instructions.value = profile.ai_instructions
    enabled.value = profile.ai_instructions_enabled
    initialInstructions.value = profile.ai_instructions.trim()
    initialEnabled.value = profile.ai_instructions_enabled
  } catch (err) {
    loadFailed.value = true
    errorText.value = err instanceof Error ? err.message : 'Не удалось загрузить профиль'
  } finally {
    loading.value = false
  }
}

async function saveProfile() {
  if (loadFailed.value) return
  errorText.value = null
  savedOk.value = false
  const payload = {
    ai_instructions: instructions.value.trim(),
    ai_instructions_enabled: enabled.value
  }

  const transport = createTransport()
  if (!transport) {
    localStorage.setItem(LOCAL_PROFILE_KEY, JSON.stringify(payload))
    initialInstructions.value = payload.ai_instructions
    initialEnabled.value = payload.ai_instructions_enabled
    savedOk.value = true
    toast.success('Инструкции сохранены')
    setTimeout(() => {
      savedOk.value = false
    }, 2000)
    return
  }

  saving.value = true
  try {
    const updated = await transport.updateProfile(payload)
    instructions.value = updated.ai_instructions
    enabled.value = updated.ai_instructions_enabled
    initialInstructions.value = updated.ai_instructions.trim()
    initialEnabled.value = updated.ai_instructions_enabled
    savedOk.value = true
    toast.success('Инструкции сохранены')
    setTimeout(() => {
      savedOk.value = false
    }, 2000)
  } catch (err) {
    const msg = err instanceof Error ? err.message : 'Не удалось сохранить инструкции'
    errorText.value = msg
    toast.error(msg)
  } finally {
    saving.value = false
  }
}

async function handleCreateSpace() {
  const name = newSpaceName.value.trim()
  if (!name || creatingSpace.value) return
  creatingSpace.value = true
  try {
    const created = await spacesStore.createSpace(name, newSpaceHint.value.trim())
    newSpaceName.value = ''
    newSpaceHint.value = ''
    if (created) {
      expandedSpaceId.value = created.id
      await spacesStore.loadMembers(created.id)
      toast.success(`Пространство «${created.name}» создано`)
    }
  } catch (err) {
    toast.error(err instanceof Error ? err.message : 'Не удалось создать пространство')
  } finally {
    creatingSpace.value = false
  }
}

async function toggleSpaceDetails(spaceId: string) {
  if (expandedSpaceId.value === spaceId) {
    expandedSpaceId.value = null
    return
  }
  expandedSpaceId.value = spaceId
  if (!spacesStore.membersBySpace[spaceId]) {
    busySpaceAction.value = { ...busySpaceAction.value, [spaceId]: true }
    try {
      await spacesStore.loadMembers(spaceId)
    } catch {
      toast.error('Не удалось загрузить участников')
    } finally {
      busySpaceAction.value = { ...busySpaceAction.value, [spaceId]: false }
    }
  }
}

async function handleGenerateInvite(spaceId: string) {
  busySpaceAction.value = { ...busySpaceAction.value, [spaceId]: true }
  try {
    const invite = await spacesStore.createInvite(spaceId)
    if (invite) {
      const origin = typeof window !== 'undefined' ? window.location.origin : ''
      const fullUrl = `${origin}${invite.invite_path}`
      inviteUrls.value = { ...inviteUrls.value, [spaceId]: fullUrl }
      await navigator.clipboard?.writeText(fullUrl)
      toast.success('Ссылка-приглашение скопирована')
    }
  } catch (err) {
    toast.error(err instanceof Error ? err.message : 'Не удалось создать приглашение')
  } finally {
    busySpaceAction.value = { ...busySpaceAction.value, [spaceId]: false }
  }
}

async function handleCopyInvite(spaceId: string) {
  const url = inviteUrls.value[spaceId]
  if (!url) return
  await navigator.clipboard?.writeText(url)
  toast.success('Ссылка скопирована')
}

async function handleRemoveMember(spaceId: string, userId: string) {
  busySpaceAction.value = { ...busySpaceAction.value, [spaceId]: true }
  try {
    await spacesStore.removeMember(spaceId, userId)
    toast.info('Участник удалён из пространства')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : 'Не удалось удалить участника')
  } finally {
    busySpaceAction.value = { ...busySpaceAction.value, [spaceId]: false }
  }
}

async function handleDeleteSpace(spaceId: string, name: string) {
  busySpaceAction.value = { ...busySpaceAction.value, [spaceId]: true }
  try {
    await spacesStore.deleteSpace(spaceId)
    if (expandedSpaceId.value === spaceId) {
      expandedSpaceId.value = null
    }
    toast.info(`Пространство «${name}» удалено`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : 'Не удалось удалить пространство')
  } finally {
    busySpaceAction.value = { ...busySpaceAction.value, [spaceId]: false }
  }
}

async function handleForceRefresh() {
  await notesStore.triggerSyncNow()
  await applyUpdateAndClearCache()
}

async function handleLogout() {
  await authStore.signOut()
  await notesStore.onAuthSignedOut()
  spacesStore.reset()
  await router.replace('/login')
}

const telegramStatus = ref<TelegramIntegrationStatus | null>(null)
const telegramLoading = shallowRef(false)
const exportBusy = shallowRef<string | null>(null)
const tgGuideOpen = shallowRef(false)
const shortcutsGuideOpen = shallowRef(false)

const shortcutsEndpointUrl = computed(() => {
  if (typeof window === 'undefined') return '/api/v1/notes/text'
  return `${window.location.origin}/api/v1/notes/text`
})

const shortcutsLoginUrl = computed(() => {
  if (typeof window === 'undefined') return '/api/auth/login'
  return `${window.location.origin}/api/auth/login`
})

const shortcutsLoginBody = '{"email":"ваш@email","password":"ваш_пароль"}'
const shortcutsNoteBody = '{"client_id":"shortcut-uuid","text":"Продиктованный текст","source":"shortcuts"}'

async function copyText(text: string, message: string) {
  await navigator.clipboard?.writeText(text)
  toast.success(message)
}

async function loadTelegramStatus() {
  const transport = createTransport()
  if (!transport || !authStore.isAuthenticated) return
  try {
    telegramStatus.value = await transport.getTelegramIntegration()
  } catch {
    // non-fatal
  }
}

async function handleGenerateTelegramLink() {
  const transport = createTransport()
  if (!transport || telegramLoading.value) return
  telegramLoading.value = true
  try {
    telegramStatus.value = await transport.generateTelegramLinkToken()
    toast.success('Код привязки для Telegram создан')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : 'Не удалось создать код')
  } finally {
    telegramLoading.value = false
  }
}

async function handleCopyTelegramCommand() {
  const token = telegramStatus.value?.link_token
  if (!token) return
  await copyText(`/start ${token}`, 'Команда /start скопирована')
}

async function handleUnlinkTelegram() {
  const transport = createTransport()
  if (!transport || telegramLoading.value) return
  telegramLoading.value = true
  try {
    await transport.unlinkTelegram()
    telegramStatus.value = {
      connected: false,
      chat_id_masked: null,
      link_token: null,
      bot_username: telegramStatus.value?.bot_username ?? null
    }
    toast.info('Telegram отвязан')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : 'Не удалось отвязать Telegram')
  } finally {
    telegramLoading.value = false
  }
}

async function handleCopyShortcutsUrl() {
  await copyText(shortcutsEndpointUrl.value, 'URL эндпоинта скопирован')
}

function triggerBlobDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}

async function handleExport(kind: 'zip' | 'single' | 'ics') {
  if (exportBusy.value) return
  exportBusy.value = kind
  try {
    const transport = createTransport()
    if (transport && !notesStore.isOffline && authStore.isAuthenticated) {
      if (kind === 'zip') {
        const blob = await transport.downloadExportBlob('/notes/export/markdown?format=zip')
        triggerBlobDownload(blob, 'popolochkam-obsidian.zip')
        toast.success('Архив для Obsidian / Notion скачан')
        return
      }
      if (kind === 'single') {
        const blob = await transport.downloadExportBlob('/notes/export/markdown?format=single')
        triggerBlobDownload(blob, 'popolochkam-notes.md')
        toast.success('Markdown-база скачана')
        return
      }
      const blob = await transport.downloadExportBlob('/notes/export/calendar.ics')
      triggerBlobDownload(blob, 'popolochkam-tasks.ics')
      toast.success('Календарь задач (.ics) скачан')
      return
    }

    if (kind === 'ics') {
      const lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Popolochkam//Local//RU']
      for (const note of notesStore.sortedNotes) {
        const hasOpen = note.action_items.some((a) => !a.done)
        if (!note.due_at && !hasOpen) continue
        const start = new Date(note.due_at || note.recorded_at)
        const end = new Date(start.getTime() + 3600_000)
        const fmt = (d: Date) => d.toISOString().replace(/[-:]/g, '').replace(/\.\d{3}Z$/, 'Z')
        lines.push(
          'BEGIN:VEVENT',
          `UID:${note.id}@popolochkam.app`,
          `DTSTAMP:${fmt(new Date())}`,
          `DTSTART:${fmt(start)}`,
          `DTEND:${fmt(end)}`,
          `SUMMARY:${note.title}`,
          'END:VEVENT'
        )
      }
      lines.push('END:VCALENDAR')
      triggerBlobDownload(new Blob([lines.join('\r\n')], { type: 'text/calendar;charset=utf-8' }), 'popolochkam-tasks.ics')
      toast.success('Локальный календарь (.ics) скачан')
      return
    }

    const md = notesStore.sortedNotes.map((n) => noteToMarkdown(n)).join('\n\n---\n\n')
    triggerBlobDownload(new Blob([md], { type: 'text/markdown;charset=utf-8' }), 'popolochkam-notes.md')
    toast.success('Локальная Markdown-база скачана')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : 'Ошибка экспорта')
  } finally {
    exportBusy.value = null
  }
}

const systemNotifSupported = isSystemNotificationsSupported()
const systemNotifEnabled = shallowRef(isSystemNotificationsEnabled())
const systemNotifPermission = shallowRef<SystemNotificationPermission>('prompt')
const systemNotifBusy = shallowRef(false)

const androidApkUrl = computed(() => {
  const custom = import.meta.env.VITE_ANDROID_APK_URL?.trim()
  return custom || '/downloads/popolochkam.apk'
})

const systemNotifStatusLabel = computed(() => {
  if (!systemNotifSupported || systemNotifPermission.value === 'unsupported') {
    return 'Не поддерживаются'
  }
  if (systemNotifPermission.value === 'denied') return 'Заблокированы в системе'
  if (systemNotifPermission.value === 'granted' && systemNotifEnabled.value) {
    return 'Включены'
  }
  if (systemNotifPermission.value === 'granted') return 'Выключены'
  return 'Требуется разрешение'
})

async function refreshSystemNotifPermission() {
  systemNotifPermission.value = await getSystemNotificationPermission()
}

async function handleEnableSystemNotifications() {
  if (systemNotifBusy.value) return
  systemNotifBusy.value = true
  try {
    const perm = await requestSystemNotificationPermission()
    systemNotifPermission.value = perm
    if (perm === 'granted') {
      setSystemNotificationsEnabled(true)
      systemNotifEnabled.value = true
      toast.success('Системные уведомления включены')
    } else if (perm === 'denied') {
      toast.error('Доступ к уведомлениям заблокирован в настройках')
    } else {
      toast.info('Разрешение на уведомления не выдано')
    }
  } finally {
    systemNotifBusy.value = false
  }
}

function handleToggleSystemNotifications() {
  const next = !systemNotifEnabled.value
  setSystemNotificationsEnabled(next)
  systemNotifEnabled.value = next
  toast.info(next ? 'Уведомления в ленту телефона включены' : 'Уведомления в ленту телефона выключены')
}

async function handleTestSystemNotification() {
  const sent = await dispatchSystemNotification({
    id: `test-${Date.now()}`,
    title: 'По полочкам',
    body: 'Уведомления работают — новые события появятся в ленте телефона',
    route: '/notifications'
  })
  if (sent) {
    toast.success('Тестовое уведомление отправлено')
  } else {
    toast.error('Не удалось отправить уведомление')
  }
}

const resolvedApkUrl = computed(() =>
  resolveAbsoluteApkUrl(latestApkUrl.value || androidApkUrl.value)
)

async function handleCheckApkUpdate() {
  const hasUpdate = await checkForApkUpdate({ forceNotify: true })
  await checkApkFileAvailability(resolvedApkUrl.value)
  if (hasUpdate && latestApkVersion.value) {
    toast.info(`Доступна новая версия APK: v${latestApkVersion.value}`)
  } else {
    toast.success(`У вас актуальная версия (v${currentAppVersion})`)
  }
}

onMounted(() => {
  void loadProfile()
  void loadUserContext()
  void loadTelegramStatus()
  void refreshSystemNotifPermission()
  void checkApkFileAvailability(resolvedApkUrl.value)
  if (spacesStore.isSupported && authStore.isAuthenticated) {
    void spacesStore.loadSpaces()
  }
})
</script>

<template>
  <main class="settings-page" :class="{ 'settings-page--faq': activeSection === 'faq' }">
    <div class="settings-topbar" :class="{ 'settings-topbar--faq': activeSection === 'faq' }">
      <div class="settings-topbar-title">
        <component :is="sectionMeta.icon" :size="19" class="accent-icon" />
        <h1 class="page-title">{{ sectionMeta.title }}</h1>
      </div>
      <button type="button" class="btn-outline" @click="openSettingsDrawer()">
        <Menu :size="15" />
        <span>Разделы</span>
      </button>
    </div>

    <template v-if="activeSection === 'profile'">
      <section class="profile-card">
        <div class="account-block account-block--first">
          <span class="account-label">Аккаунт</span>
          <div class="account-line">
            <span class="account-email">
              {{ authStore.userEmail || 'Локальный режим' }}
            </span>
            <button
              v-if="authStore.isAuthEnabled && authStore.isAuthenticated"
              type="button"
              class="btn-outline btn-outline--danger"
              @click="handleLogout"
            >
              <LogOut :size="15" />
              <span>Выйти</span>
            </button>
          </div>
        </div>

        <div class="prefs-row">
          <div class="pref-item">
            <span class="account-label">Синхронизация</span>
            <SyncBadge
              :health="notesStore.syncHealth"
              :pending-count="notesStore.pendingCount"
              :error-message="notesStore.lastSyncError"
              @sync-click="notesStore.triggerSyncNow()"
            />
          </div>

          <div class="pref-item">
            <span class="account-label">Приложение</span>
            <button
              type="button"
              class="btn-outline"
              :disabled="isUpdating"
              title="Синхронизировать, очистить кэш и загрузить свежую версию"
              @click="handleForceRefresh"
            >
              <RefreshCw :size="14" :class="{ 'spin-icon': isUpdating }" />
              <span>{{ isUpdating ? 'Обновление…' : 'Обновить и сбросить кэш' }}</span>
            </button>
          </div>

          <div class="pref-item">
            <span class="account-label">Тема оформления</span>
            <div class="theme-segmented" role="group" aria-label="Тема оформления">
              <button
                type="button"
                class="theme-seg-btn"
                :class="{ 'theme-seg-btn--active': theme === 'light' }"
                @click="setTheme('light')"
              >
                <Sun :size="14" />
                <span>Светлая</span>
              </button>
              <button
                type="button"
                class="theme-seg-btn"
                :class="{ 'theme-seg-btn--active': theme === 'dark' }"
                @click="setTheme('dark')"
              >
                <Moon :size="14" />
                <span>Тёмная</span>
              </button>
            </div>
          </div>
        </div>
      </section>

      <section class="profile-card">
        <header class="card-header card-header--between">
          <div>
            <h2 class="card-title">Память о вас</h2>
            <p class="card-subtitle">
              Проекты, люди и термины, которые система запомнила из ваших личных заметок
            </p>
          </div>

          <button
            v-if="contextItems.length > 0"
            type="button"
            class="btn-outline btn-outline--danger"
            :disabled="contextBusy"
            @click="handleClearContext"
          >
            <Trash2 :size="14" />
            <span>Очистить всё</span>
          </button>
        </header>

        <div v-if="contextLoading" class="spaces-loading">
          <Loader2 :size="16" class="spin-icon" />
          <span>Загружаем накопленный контекст…</span>
        </div>

        <div v-else-if="contextItems.length === 0" class="spaces-empty">
          Пока нет накопленных фактов — они появятся автоматически после создания или редактирования заметок.
        </div>

        <ul v-else class="context-list">
          <li v-for="item in contextItems" :key="item.id" class="context-item">
            <div class="context-item-body">
              <div class="context-item-head">
                <span class="context-badge">{{ contextCategoryLabel(item.category) }}</span>
                <strong class="context-title">{{ item.title }}</strong>
              </div>
              <p class="context-summary">{{ item.summary }}</p>
            </div>
            <button
              type="button"
              class="btn-outline btn-outline--danger context-del-btn"
              :disabled="contextBusy"
              title="Удалить запись"
              aria-label="Удалить запись"
              @click="handleDeleteContextItem(item.id)"
            >
              <Trash2 :size="14" />
            </button>
          </li>
        </ul>
      </section>

      <section class="profile-card">
        <header class="card-header card-header--between">
          <div>
            <h2 class="card-title">
              <Bell :size="17" class="accent-icon inline-title-icon" />
              Уведомления на телефоне
            </h2>
            <p class="card-subtitle">
              Дублировать новые события в системную ленту уведомлений, даже когда раздел уведомлений закрыт
            </p>
          </div>
          <span
            class="integration-badge"
            :class="{ 'integration-badge--ok': systemNotifPermission === 'granted' && systemNotifEnabled }"
          >
            {{ systemNotifStatusLabel }}
          </span>
        </header>

        <div class="integration-actions">
          <button
            v-if="systemNotifSupported && systemNotifPermission !== 'granted'"
            type="button"
            class="btn-primary"
            :disabled="systemNotifBusy || systemNotifPermission === 'denied'"
            @click="handleEnableSystemNotifications"
          >
            <Loader2 v-if="systemNotifBusy" :size="14" class="spin-icon" />
            <Bell v-else :size="14" />
            <span>Разрешить уведомления</span>
          </button>

          <template v-else-if="systemNotifPermission === 'granted'">
            <button
              type="button"
              class="btn-outline"
              @click="handleToggleSystemNotifications"
            >
              <span>{{ systemNotifEnabled ? 'Выключить дублирование' : 'Включить дублирование' }}</span>
            </button>
            <button
              v-if="systemNotifEnabled"
              type="button"
              class="btn-outline"
              @click="handleTestSystemNotification"
            >
              <span>Проверить</span>
            </button>
          </template>
        </div>

        <p v-if="systemNotifPermission === 'denied'" class="card-subtitle">
          Разрешение отклонено. Включите уведомления для «По полочкам» в настройках Android или браузера.
        </p>
      </section>

      <section class="profile-card">
        <header class="card-header card-header--between">
          <div>
            <h2 class="card-title">
              <Smartphone :size="17" class="accent-icon inline-title-icon" />
              Мобильное приложение (Android)
            </h2>
            <p class="card-subtitle">
              Текущая версия: <strong>v{{ currentAppVersion }}</strong>. Пока официальные магазины приложений недоступны, актуальную сборку для Android можно скачать напрямую в формате APK
            </p>
          </div>
          <span
            class="integration-badge"
            :class="{ 'integration-badge--ok': hasApkUpdate && apkFileAvailable !== false }"
          >
            {{
              hasApkUpdate && latestApkVersion
                ? `Доступна v${latestApkVersion}`
                : apkFileAvailable === false
                  ? 'Файл не загружен'
                  : 'Только Android'
            }}
          </span>
        </header>

        <div class="integration-actions">
          <button
            v-if="apkFileAvailable === false"
            type="button"
            class="btn-primary apk-download-btn"
            disabled
            title="Сборка APK ещё не выложена по указанному адресу"
          >
            <Download :size="15" />
            <span>APK пока не выложен</span>
          </button>
          <button
            v-else-if="hasApkUpdate"
            type="button"
            class="btn-primary apk-download-btn"
            @click="startApkUpdate(resolvedApkUrl)"
          >
            <Download :size="15" />
            <span>Обновить до v{{ latestApkVersion }}</span>
          </button>
          <a
            v-else
            :href="resolvedApkUrl"
            download="popolochkam.apk"
            target="_blank"
            rel="noopener noreferrer"
            class="btn-primary apk-download-btn"
          >
            <Download :size="15" />
            <span>Скачать актуальный APK</span>
          </a>
          <button
            type="button"
            class="btn-outline"
            :disabled="checkingApkUpdate"
            @click="handleCheckApkUpdate"
          >
            <RefreshCw :size="14" :class="{ 'spin-icon': checkingApkUpdate }" />
            <span>{{ checkingApkUpdate ? 'Проверка…' : 'Проверить обновление' }}</span>
          </button>
          <button
            type="button"
            class="btn-outline"
            @click="copyText(resolvedApkUrl, 'Ссылка на APK скопирована')"
          >
            <Copy :size="14" />
            <span>Копировать ссылку</span>
          </button>
        </div>

        <p v-if="apkFileAvailable === false" class="card-subtitle">
          Файл сборки ещё не загружен по адресу <code>{{ resolvedApkUrl }}</code>. Положите собранный файл в <code>apps/client/public/downloads/popolochkam.apk</code> или укажите URL в <code>VITE_ANDROID_APK_URL</code>.
        </p>

        <p class="card-subtitle">
          На iPhone и десктопе используйте веб-версию (PWA) и интеграцию с Apple Shortcuts. Для установки APK на Android разрешите установку из неизвестных источников для браузера.
        </p>
      </section>

      <section class="profile-card">
        <header class="card-header">
          <div>
            <h2 class="card-title">Экспорт базы знаний</h2>
            <p class="card-subtitle">
              Выгрузите заметки для Obsidian / Notion или импортируйте открытые задачи в календарь
            </p>
          </div>
        </header>

        <div class="export-actions-row">
          <button
            type="button"
            class="btn-outline"
            :disabled="exportBusy !== null"
            @click="handleExport('zip')"
          >
            <Loader2 v-if="exportBusy === 'zip'" :size="14" class="spin-icon" />
            <Download v-else :size="14" />
            <span>Obsidian / Notion (.zip Markdown)</span>
          </button>
          <button
            type="button"
            class="btn-outline"
            :disabled="exportBusy !== null"
            @click="handleExport('single')"
          >
            <Loader2 v-if="exportBusy === 'single'" :size="14" class="spin-icon" />
            <FileText v-else :size="14" />
            <span>Единый файл (.md)</span>
          </button>
          <button
            type="button"
            class="btn-outline"
            :disabled="exportBusy !== null"
            @click="handleExport('ics')"
          >
            <Loader2 v-if="exportBusy === 'ics'" :size="14" class="spin-icon" />
            <Calendar v-else :size="14" />
            <span>Календарь задач (.ics)</span>
          </button>
        </div>
      </section>

      <section class="profile-card">
        <header class="card-header">
          <div>
            <h2 class="card-title">Внешние каналы захвата</h2>
            <p class="card-subtitle">
              Диктуйте и отправляйте заметки прямо из Telegram или Apple Shortcuts (iPhone / Watch)
            </p>
          </div>
        </header>

        <div class="integration-item">
          <div class="integration-head">
            <span class="integration-title">
              <MessageCircle :size="15" class="accent-icon" />
              <strong>Telegram-бот</strong>
            </span>
            <span v-if="telegramStatus?.connected" class="integration-badge integration-badge--ok">
              Подключён ({{ telegramStatus.chat_id_masked }})
            </span>
            <span v-else class="integration-badge">Не подключён</span>
          </div>
          <p class="integration-desc">
            Принимает текстовые и голосовые сообщения и сразу отправляет их в ваш пайплайн «По полочкам».
          </p>
          <div class="integration-actions">
            <button
              v-if="authStore.isAuthenticated"
              type="button"
              class="btn-outline"
              :disabled="telegramLoading"
              @click="handleGenerateTelegramLink"
            >
              <Loader2 v-if="telegramLoading" :size="14" class="spin-icon" />
              <Link2 v-else :size="14" />
              <span>{{ telegramStatus?.connected ? 'Перепривязать бота' : 'Получить код привязки' }}</span>
            </button>
            <button
              v-if="telegramStatus?.connected"
              type="button"
              class="btn-outline btn-outline--danger"
              :disabled="telegramLoading"
              @click="handleUnlinkTelegram"
            >
              <span>Отвязать</span>
            </button>
            <button
              type="button"
              class="btn-outline"
              @click="tgGuideOpen = !tgGuideOpen"
            >
              <ChevronUp v-if="tgGuideOpen" :size="14" />
              <ChevronDown v-else :size="14" />
              <span>{{ tgGuideOpen ? 'Скрыть инструкцию' : 'Как настроить' }}</span>
            </button>
          </div>
          <div v-if="telegramStatus?.link_token" class="tg-token-box">
            <span>
              Отправьте боту
              <a
                v-if="telegramStatus.bot_username"
                :href="`https://t.me/${telegramStatus.bot_username}`"
                target="_blank"
                rel="noopener noreferrer"
                class="guide-link"
              >
                @{{ telegramStatus.bot_username }}
                <ExternalLink :size="12" />
              </a>:
              <code>/start {{ telegramStatus.link_token }}</code>
            </span>
            <button type="button" class="btn-outline" @click="handleCopyTelegramCommand">
              <Copy :size="13" />
              <span>Копировать</span>
            </button>
          </div>

          <div v-if="tgGuideOpen" class="guide-panel">
            <ol class="guide-steps">
              <li class="guide-step">
                <strong>Получите код привязки:</strong> нажмите кнопку «Получить код привязки» выше — появится одноразовая команда <code>/start …</code>.
              </li>
              <li class="guide-step">
                <strong>Откройте бота в Telegram:</strong>
                <template v-if="telegramStatus?.bot_username">
                  перейдите к
                  <a
                    :href="`https://t.me/${telegramStatus.bot_username}`"
                    target="_blank"
                    rel="noopener noreferrer"
                    class="guide-link"
                  >
                    @{{ telegramStatus.bot_username }}
                    <ExternalLink :size="12" />
                  </a>
                  и нажмите «Start» / «Запустить».
                </template>
                <template v-else>
                  найдите вашего бота «По полочкам» в Telegram и откройте чат с ним.
                </template>
              </li>
              <li class="guide-step">
                <strong>Отправьте команду привязки:</strong> скопируйте команду <code>/start …</code> кнопкой «Копировать» и отправьте её боту.
              </li>
              <li class="guide-step">
                <strong>Отправляйте заметки:</strong> пишите текст, надиктовывайте голосовые сообщения или пересылайте сообщения из других чатов — они сразу появятся в разделе «Полочки».
              </li>
            </ol>
          </div>
        </div>

        <div class="integration-item">
          <div class="integration-head">
            <span class="integration-title">
              <Smartphone :size="15" class="accent-icon" />
              <strong>Apple Shortcuts (iPhone / Watch)</strong>
            </span>
          </div>
          <p class="integration-desc">
            Надиктуйте мысль через Siri или кнопку на экране — команда отправит её прямо в «По полочкам».
          </p>
          <div class="invite-url-box">
            <input :value="shortcutsEndpointUrl" type="text" readonly class="invite-url-input" />
            <button type="button" class="btn-outline" @click="handleCopyShortcutsUrl">
              <Copy :size="14" />
              <span>Копировать URL</span>
            </button>
          </div>
          <div class="integration-actions">
            <button
              type="button"
              class="btn-outline"
              @click="shortcutsGuideOpen = !shortcutsGuideOpen"
            >
              <ChevronUp v-if="shortcutsGuideOpen" :size="14" />
              <ChevronDown v-else :size="14" />
              <span>{{ shortcutsGuideOpen ? 'Скрыть инструкцию' : 'Пошаговая инструкция' }}</span>
            </button>
          </div>

          <div v-if="shortcutsGuideOpen" class="guide-panel">
            <ol class="guide-steps">
              <li class="guide-step">
                <strong>Создайте новую команду:</strong> откройте приложение <em>Команды (Shortcuts)</em> на iPhone → нажмите <strong>+</strong>.
              </li>
              <li class="guide-step">
                <strong>Шаг 1 — Авторизация:</strong> добавьте действие <em>«Получить содержимое URL»</em> (POST, тело JSON), чтобы получить токен входа:
                <div class="guide-code-row">
                  <code class="guide-code">{{ shortcutsLoginUrl }}</code>
                  <button type="button" class="btn-outline btn-copy-sm" @click="copyText(shortcutsLoginUrl, 'URL входа скопирован')">
                    <Copy :size="12" />
                    <span>URL</span>
                  </button>
                </div>
                <div class="guide-code-row">
                  <code class="guide-code">{{ shortcutsLoginBody }}</code>
                  <button type="button" class="btn-outline btn-copy-sm" @click="copyText(shortcutsLoginBody, 'JSON для входа скопирован')">
                    <Copy :size="12" />
                    <span>JSON</span>
                  </button>
                </div>
                <span>Затем добавьте <em>«Получить значение для ключа»</em> с ключом <code>access_token</code>.</span>
              </li>
              <li class="guide-step">
                <strong>Шаг 2 — Диктовка:</strong> добавьте действие <em>«Диктовать текст»</em> (Dictate Text).
              </li>
              <li class="guide-step">
                <strong>Шаг 3 — Отправка заметки:</strong> добавьте <em>«Получить содержимое URL»</em> (метод <code>POST</code>, тело <code>JSON</code>):
                <div class="guide-code-row">
                  <code class="guide-code">{{ shortcutsEndpointUrl }}</code>
                  <button type="button" class="btn-outline btn-copy-sm" @click="copyText(shortcutsEndpointUrl, 'URL заметки скопирован')">
                    <Copy :size="12" />
                    <span>URL</span>
                  </button>
                </div>
                <span>Заголовок <code>Authorization</code>:</span>
                <div class="guide-code-row">
                  <code class="guide-code">Bearer [Значение словаря access_token]</code>
                  <button type="button" class="btn-outline btn-copy-sm" @click="copyText('Bearer ', 'Префикс Bearer скопирован')">
                    <Copy :size="12" />
                    <span>Bearer</span>
                  </button>
                </div>
                <span>Тело запроса JSON (подставьте «Продиктованный текст» в <code>text</code>):</span>
                <div class="guide-code-row">
                  <code class="guide-code">{{ shortcutsNoteBody }}</code>
                  <button type="button" class="btn-outline btn-copy-sm" @click="copyText(shortcutsNoteBody, 'Шаблон JSON скопирован')">
                    <Copy :size="12" />
                    <span>JSON</span>
                  </button>
                </div>
              </li>
              <li class="guide-step">
                <strong>Для Apple Watch:</strong> в настройках команды включите <em>«Показать на Apple Watch»</em> и в поле <code>source</code> укажите <code>"watch"</code>. Назовите команду коротко, например «Записать мысль» — её можно запускать через Siri или с циферблата.
              </li>
            </ol>
          </div>
        </div>
      </section>
    </template>

    <section v-else-if="activeSection === 'spaces'" class="profile-card">
      <header class="card-header">
        <div>
          <h2 class="card-title">Совместные списки и заметки</h2>
          <p class="card-subtitle">
            Создавайте общие пространства для семьи или команды и делитесь ссылкой-приглашением
          </p>
        </div>
      </header>

      <div v-if="!spacesStore.isSupported || !authStore.isAuthenticated" class="spaces-empty">
        Войдите в аккаунт, чтобы создавать общие пространства и приглашать участников.
      </div>

      <template v-else>
        <form class="space-create-form" @submit.prevent="handleCreateSpace">
          <input
            v-model="newSpaceName"
            type="text"
            class="space-input"
            maxlength="120"
            placeholder="Название пространства (например: Семья)"
            required
          />
          <input
            v-model="newSpaceHint"
            type="text"
            class="space-input"
            maxlength="300"
            placeholder="Подсказка по темам (по желанию: покупки, дом, дети)"
          />
          <button
            type="submit"
            class="btn-primary space-create-btn"
            :disabled="creatingSpace || !newSpaceName.trim()"
          >
            <Loader2 v-if="creatingSpace" :size="15" class="spin-icon" />
            <Plus v-else :size="15" />
            <span>{{ creatingSpace ? 'Создание…' : 'Создать пространство' }}</span>
          </button>
        </form>

        <div v-if="spacesStore.loading" class="spaces-loading">
          <Loader2 :size="16" class="spin-icon" />
          <span>Загружаем пространства…</span>
        </div>

        <div v-else-if="spacesStore.spaces.length === 0" class="spaces-empty">
          Пока нет общих пространств — создайте первое или перейдите по ссылке-приглашению.
        </div>

        <div v-else class="spaces-list">
          <article v-for="space in spacesStore.spaces" :key="space.id" class="space-item">
            <div class="space-item-top">
              <div>
                <h3 class="space-name">{{ space.name }}</h3>
                <p class="space-meta">
                  Участников: {{ space.member_count }} ·
                  {{ space.role === 'owner' ? 'Владелец' : 'Участник' }}
                  <template v-if="space.ai_routing_hint">
                    · {{ space.ai_routing_hint }}
                  </template>
                </p>
              </div>
              <button
                type="button"
                class="btn-outline"
                @click="toggleSpaceDetails(space.id)"
              >
                {{ expandedSpaceId === space.id ? 'Скрыть' : 'Управление' }}
              </button>
            </div>

            <div v-if="expandedSpaceId === space.id" class="space-details">
              <div v-if="space.role === 'owner'" class="space-invite-row">
                <button
                  type="button"
                  class="btn-outline"
                  :disabled="busySpaceAction[space.id]"
                  @click="handleGenerateInvite(space.id)"
                >
                  <Loader2 v-if="busySpaceAction[space.id]" :size="14" class="spin-icon" />
                  <Link2 v-else :size="14" />
                  <span>Создать и скопировать приглашение</span>
                </button>

                <div v-if="inviteUrls[space.id]" class="invite-url-box">
                  <input
                    :value="inviteUrls[space.id]"
                    type="text"
                    readonly
                    class="invite-url-input"
                  />
                  <button
                    type="button"
                    class="btn-outline"
                    @click="handleCopyInvite(space.id)"
                  >
                    <Copy :size="14" />
                  </button>
                </div>
              </div>

              <div class="members-block">
                <span class="account-label">Участники</span>
                <ul class="members-list">
                  <li
                    v-for="m in spacesStore.membersBySpace[space.id] ?? []"
                    :key="m.user_id"
                    class="member-row"
                  >
                    <span>
                      <strong>{{ m.label }}</strong>
                      <span v-if="m.email" class="member-email"> ({{ m.email }})</span>
                      · {{ m.role === 'owner' ? 'Владелец' : 'Участник' }}
                    </span>
                    <button
                      v-if="m.role !== 'owner' && (space.role === 'owner' || m.user_id === authStore.userId)"
                      type="button"
                      class="btn-outline btn-outline--danger"
                      :disabled="busySpaceAction[space.id]"
                      @click="handleRemoveMember(space.id, m.user_id)"
                    >
                      {{ m.user_id === authStore.userId ? 'Выйти' : 'Удалить' }}
                    </button>
                  </li>
                </ul>
              </div>

              <div v-if="space.role === 'owner'" class="space-danger-row">
                <button
                  type="button"
                  class="btn-outline btn-outline--danger"
                  :disabled="busySpaceAction[space.id]"
                  @click="handleDeleteSpace(space.id, space.name)"
                >
                  <Trash2 :size="14" />
                  <span>Удалить пространство</span>
                </button>
              </div>
            </div>
          </article>
        </div>
      </template>
    </section>

    <section v-else-if="activeSection === 'ai'" class="profile-card">
      <header class="card-header card-header--between">
        <div>
          <h2 class="card-title">Персональные правила</h2>
          <p class="card-subtitle">
            Расскажите о своей работе, проектах и привычных тегах, чтобы заметки разбирались точнее
          </p>
        </div>

        <label class="toggle-switch" :title="enabled ? 'Инструкции включены' : 'Инструкции выключены'">
          <span class="toggle-state-text">{{ enabled ? 'Вкл' : 'Выкл' }}</span>
          <input v-model="enabled" type="checkbox" class="toggle-input" :disabled="loadFailed" />
          <span class="toggle-track" />
        </label>
      </header>

      <textarea
        v-model="instructions"
        rows="8"
        maxlength="4000"
        class="instructions-textarea"
        :disabled="loading || loadFailed"
        placeholder="Например: Сфера — дизайн и разработка интерфейсов. В заметках часто встречаются рабочие термины и названия проектов. Задачи формулировать кратко. Предпочтительные теги: работа, проект, дом, покупки, идеи."
      />

      <div class="instructions-footer">
        <span class="char-counter">{{ instructions.length }} / 4000</span>

        <div class="save-group">
          <button
            v-if="loadFailed"
            type="button"
            class="btn-outline"
            :disabled="loading"
            @click="loadProfile"
          >
            <RefreshCw :size="14" :class="{ 'spin-icon': loading }" />
            <span>Повторить загрузку</span>
          </button>

          <span v-if="errorText" class="error-inline">{{ errorText }}</span>
          <span v-else-if="savedOk" class="saved-inline">
            <Check :size="15" />
            <span>Сохранено</span>
          </span>

          <button
            type="button"
            class="btn-primary"
            :disabled="saving || loading || loadFailed || !isDirty"
            @click="saveProfile"
          >
            {{ saving ? 'Сохранение…' : 'Сохранить инструкции' }}
          </button>
        </div>
      </div>
    </section>

    <section v-else class="faq-workspace" aria-label="Чат помощи и FAQ">
      <FaqAssistant variant="page" />
    </section>
  </main>
</template>

<style scoped>
.settings-page {
  max-width: 760px;
  margin: 0 auto;
  padding: 20px 16px 32px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.settings-page--faq {
  width: 100%;
  max-width: none;
  flex: 1;
  min-height: 0;
  margin: 0;
  padding: 0;
  gap: 0;
  overflow: hidden;
}

.settings-topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-shrink: 0;
}

.settings-topbar--faq {
  width: 100%;
  padding: 10px 16px;
  border-bottom: 1px solid var(--border-subtle);
  background: var(--bg-surface);
}

@media (min-width: 820px) {
  .settings-topbar--faq {
    padding: 12px 24px;
  }
}

.settings-topbar-title {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  flex: 1;
}

.page-title {
  margin: 0;
  font-size: 1.2rem;
  font-weight: 700;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

@media (max-width: 480px) {
  .page-title {
    font-size: 1.05rem;
  }
}

.faq-workspace {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
  overflow: hidden;
  background: var(--bg-canvas);
}

.profile-card {
  padding: 20px;
  border-radius: var(--radius-lg);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.card-header {
  display: flex;
  align-items: flex-start;
  gap: 12px;
}

.card-header--between {
  justify-content: space-between;
}

.accent-icon {
  color: var(--accent-primary);
  flex-shrink: 0;
}

.card-title {
  margin: 0;
  font-size: 1.05rem;
  font-weight: 700;
}

.card-subtitle {
  margin: 2px 0 0;
  font-size: 0.84rem;
  color: var(--text-secondary);
}

.account-block {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding-top: 12px;
  border-top: 1px solid var(--border-subtle);
}

.account-block--first {
  padding-top: 0;
  border-top: none;
}

.account-line {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.prefs-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--border-subtle);
}

.pref-item {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.account-label {
  font-size: 0.75rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--text-muted);
}

.account-email {
  font-size: 0.95rem;
  font-weight: 500;
}

.space-create-form {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.space-input {
  width: 100%;
  padding: 9px 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-strong);
  background: var(--bg-canvas);
  font-size: 0.9rem;
}

.space-create-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  align-self: flex-start;
}

.spaces-loading,
.spaces-empty {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.86rem;
  color: var(--text-muted);
}

.spaces-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.space-item {
  padding: 12px 14px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.space-item-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.space-name {
  margin: 0;
  font-size: 0.98rem;
  font-weight: 600;
}

.space-meta {
  margin: 2px 0 0;
  font-size: 0.8rem;
  color: var(--text-secondary);
}

.space-details {
  padding-top: 10px;
  border-top: 1px solid var(--border-subtle);
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.space-invite-row {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.invite-url-box {
  display: flex;
  gap: 6px;
}

.invite-url-input {
  flex: 1;
  min-width: 0;
  padding: 6px 10px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  font-size: 0.82rem;
}

.members-block {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.members-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.member-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 0.85rem;
}

.member-email {
  color: var(--text-muted);
}

.space-danger-row {
  display: flex;
  justify-content: flex-end;
}

.btn-outline {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-size: 0.85rem;
  font-weight: 500;
  white-space: nowrap;
  flex-shrink: 0;
}

.btn-outline:hover:not(:disabled) {
  background: var(--bg-surface-hover);
}

.btn-outline:disabled {
  opacity: 0.65;
  cursor: wait;
}

.btn-outline--danger {
  color: var(--status-danger);
  border-color: color-mix(in srgb, var(--status-danger) 40%, transparent);
}

.theme-segmented {
  display: inline-grid;
  grid-template-columns: repeat(2, 1fr);
  padding: 3px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  gap: 3px;
}

.theme-seg-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  padding: 5px 10px;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  font-size: 0.82rem;
  font-weight: 500;
}

.theme-seg-btn--active {
  background: var(--bg-surface);
  color: var(--text-primary);
  box-shadow: var(--shadow-sm);
  font-weight: 600;
}

.toggle-switch {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  flex-shrink: 0;
}

.toggle-state-text {
  font-size: 0.78rem;
  font-weight: 600;
  color: var(--text-secondary);
}

.toggle-input {
  position: absolute;
  opacity: 0;
  width: 0;
  height: 0;
}

.toggle-track {
  width: 44px;
  height: 24px;
  border-radius: var(--radius-full);
  background: var(--border-strong);
  position: relative;
  transition: background-color 0.2s ease;
}

.toggle-track::after {
  content: '';
  position: absolute;
  top: 3px;
  left: 3px;
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: #fff;
  transition: transform 0.2s ease;
}

.toggle-input:checked + .toggle-track {
  background: var(--accent-primary);
}

.toggle-input:checked + .toggle-track::after {
  transform: translateX(20px);
}

.instructions-textarea {
  width: 100%;
  padding: 12px 14px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-strong);
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-size: 0.94rem;
  line-height: 1.55;
  resize: vertical;
}

.instructions-textarea:focus {
  outline: none;
  border-color: var(--accent-primary);
}

.instructions-textarea:disabled {
  opacity: 0.65;
  cursor: not-allowed;
}

.instructions-footer {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.char-counter {
  font-size: 0.78rem;
  color: var(--text-muted);
}

.save-group {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}

.saved-inline {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 0.85rem;
  color: var(--status-success);
  font-weight: 500;
}

.error-inline {
  font-size: 0.85rem;
  color: var(--status-danger);
}

.btn-primary {
  padding: 9px 16px;
  border: none;
  border-radius: var(--radius-md);
  background: var(--accent-primary);
  color: var(--text-on-accent);
  font-size: 0.9rem;
  font-weight: 600;
}

.btn-primary:disabled {
  background: var(--bg-surface-muted);
  color: var(--text-muted);
  cursor: not-allowed;
}

.context-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.context-item {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 14px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
}

.context-item-body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.context-item-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.context-badge {
  padding: 2px 8px;
  border-radius: var(--radius-full);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-size: 0.72rem;
  font-weight: 600;
}

.context-title {
  font-size: 0.94rem;
  font-weight: 600;
}

.context-summary {
  margin: 0;
  font-size: 0.84rem;
  line-height: 1.45;
  color: var(--text-secondary);
}

.context-del-btn {
  flex-shrink: 0;
  padding: 6px 8px;
}

.spin-icon {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}
.export-actions-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.integration-item {
  padding: 12px 14px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.integration-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
}

.integration-title {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 0.94rem;
  white-space: nowrap;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}

.integration-badge {
  padding: 2px 8px;
  border-radius: var(--radius-full);
  background: var(--bg-surface-muted);
  color: var(--text-muted);
  font-size: 0.74rem;
  font-weight: 600;
  white-space: nowrap;
  flex-shrink: 0;
}

.integration-badge--ok {
  background: var(--status-success-soft);
  color: var(--status-success);
}

.integration-desc {
  margin: 0;
  font-size: 0.83rem;
  color: var(--text-secondary);
  line-height: 1.45;
}

.integration-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.tg-token-box {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 10px;
  border-radius: var(--radius-sm);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  font-size: 0.82rem;
}

.guide-link {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  color: var(--accent-primary);
  font-weight: 600;
  text-decoration: underline;
  text-underline-offset: 2px;
}

.guide-panel {
  margin-top: 4px;
  padding: 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
}

.guide-steps {
  margin: 0;
  padding-left: 18px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  font-size: 0.82rem;
  line-height: 1.5;
  color: var(--text-secondary);
}

.guide-step {
  display: list-item;
}

.guide-step strong {
  color: var(--text-primary);
}

.guide-code-row {
  margin: 6px 0;
  display: flex;
  align-items: center;
  gap: 6px;
}

.guide-code {
  flex: 1;
  min-width: 0;
  padding: 5px 8px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-size: 0.76rem;
  overflow-x: auto;
  white-space: nowrap;
}

.btn-copy-sm {
  padding: 4px 8px;
  font-size: 0.76rem;
}

.inline-title-icon {
  vertical-align: -3px;
  margin-right: 4px;
}

.apk-download-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  text-decoration: none;
}
</style>
