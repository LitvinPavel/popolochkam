import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { ApiSyncTransport } from '@/services/sync/ApiSyncTransport'
import { useAuthStore } from '@/stores/authStore'
import type { Space, SpaceInvite, SpaceMember } from '@/types/note'

export const useSpacesStore = defineStore('spaces', () => {
  const authStore = useAuthStore()
  const spaces = ref<Space[]>([])
  const membersBySpace = ref<Record<string, SpaceMember[]>>({})
  const loading = ref(false)
  const initialized = ref(false)

  const configuredBaseUrl = (
    import.meta.env.VITE_API_BASE_URL || (import.meta.env.PROD ? '/api' : '')
  ).trim()

  const apiTransport = configuredBaseUrl
    ? new ApiSyncTransport({
        baseUrl: configuredBaseUrl,
        token: import.meta.env.VITE_API_TOKEN ?? '',
        getToken: (forceRefresh) => authStore.getValidAccessToken(forceRefresh)
      })
    : null

  const isSupported = computed(() => Boolean(apiTransport && authStore.isAuthEnabled))

  async function loadSpaces(force = false): Promise<void> {
    if (!apiTransport || !authStore.isAuthenticated) return
    if (initialized.value && !force) return
    loading.value = true
    try {
      spaces.value = await apiTransport.listSpaces()
      initialized.value = true
    } catch {
      // ignore temporary offline errors
    } finally {
      loading.value = false
    }
  }

  async function createSpace(name: string, aiRoutingHint = ''): Promise<Space | null> {
    if (!apiTransport) return null
    const created = await apiTransport.createSpace(name, aiRoutingHint)
    spaces.value = [...spaces.value, created]
    return created
  }

  async function updateSpace(
    spaceId: string,
    patch: { name?: string; ai_routing_hint?: string }
  ): Promise<Space | null> {
    if (!apiTransport) return null
    const updated = await apiTransport.updateSpace(spaceId, patch)
    spaces.value = spaces.value.map((s) => (s.id === spaceId ? updated : s))
    return updated
  }

  async function deleteSpace(spaceId: string): Promise<void> {
    if (!apiTransport) return
    await apiTransport.deleteSpace(spaceId)
    spaces.value = spaces.value.filter((s) => s.id !== spaceId)
    delete membersBySpace.value[spaceId]
  }

  async function loadMembers(spaceId: string): Promise<SpaceMember[]> {
    if (!apiTransport) return []
    const list = await apiTransport.listSpaceMembers(spaceId)
    membersBySpace.value = { ...membersBySpace.value, [spaceId]: list }
    return list
  }

  async function removeMember(spaceId: string, userId: string): Promise<void> {
    if (!apiTransport) return
    await apiTransport.removeSpaceMember(spaceId, userId)
    if (userId === authStore.userId) {
      spaces.value = spaces.value.filter((s) => s.id !== spaceId)
      delete membersBySpace.value[spaceId]
    } else {
      const current = membersBySpace.value[spaceId] ?? []
      membersBySpace.value = {
        ...membersBySpace.value,
        [spaceId]: current.filter((m) => m.user_id !== userId)
      }
      spaces.value = spaces.value.map((s) =>
        s.id === spaceId ? { ...s, member_count: Math.max(1, s.member_count - 1) } : s
      )
    }
  }

  async function createInvite(spaceId: string, invitedEmail?: string): Promise<SpaceInvite | null> {
    if (!apiTransport) return null
    return apiTransport.createSpaceInvite(spaceId, invitedEmail)
  }

  async function getInviteInfo(token: string): Promise<SpaceInvite | null> {
    if (!apiTransport) return null
    return apiTransport.getInviteInfo(token)
  }

  async function acceptInvite(token: string): Promise<Space | null> {
    if (!apiTransport) return null
    const joined = await apiTransport.acceptInvite(token)
    const exists = spaces.value.some((s) => s.id === joined.id)
    spaces.value = exists
      ? spaces.value.map((s) => (s.id === joined.id ? joined : s))
      : [...spaces.value, joined]
    return joined
  }

  function reset(): void {
    spaces.value = []
    membersBySpace.value = {}
    initialized.value = false
  }

  return {
    spaces,
    membersBySpace,
    loading,
    initialized,
    isSupported,
    loadSpaces,
    createSpace,
    updateSpace,
    deleteSpace,
    loadMembers,
    removeMember,
    createInvite,
    getInviteInfo,
    acceptInvite,
    reset
  }
})
