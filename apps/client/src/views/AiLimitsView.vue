<script setup lang="ts">
import { computed, onMounted, ref, shallowRef } from 'vue'
import { useRouter } from 'vue-router'
import { AlertTriangle, ArrowLeft, Clock, Gauge, Loader2, RefreshCw } from 'lucide-vue-next'
import { brainApi, type BrainModelUsage, type BrainUsageSummary } from '@/services/brain/brainApi'
import { useToast } from '@/composables/useToast'
import { humanizeError } from '@/utils/errorMessages'

const router = useRouter()
const toast = useToast()

const loading = shallowRef(false)
const usage = ref<BrainUsageSummary | null>(null)

const resetLabel = computed(() => {
  const sec = usage.value?.reset_in_sec ?? 0
  if (sec <= 0) return 'скоро'
  const h = Math.floor(sec / 3600)
  const m = Math.floor((sec % 3600) / 60)
  return h > 0 ? `через ${h} ч ${m} мин` : `через ${m} мин`
})

async function loadUsage() {
  loading.value = true
  try {
    usage.value = await brainApi.getUsage()
  } catch (err) {
    toast.error(humanizeError(err, 'Не удалось загрузить статистику лимитов.'))
  } finally {
    loading.value = false
  }
}

function pct(used: number, limit: number | null): number {
  if (!limit || limit <= 0) return 0
  return Math.min(100, Math.round((used / limit) * 100))
}

function barTone(used: number, limit: number | null): string {
  const p = pct(used, limit)
  if (p >= 90) return 'bar--danger'
  if (p >= 70) return 'bar--warn'
  return 'bar--ok'
}

function formatTokens(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`
  if (n >= 1_000) return `${(n / 1_000).toFixed(n >= 10_000 ? 0 : 1)}K`
  return String(n)
}

function remainingText(item: BrainModelUsage): string {
  if (item.rpd_remaining === null || item.rpd_limit === null) return 'без лимита'
  return `осталось ${item.rpd_remaining}`
}

onMounted(() => {
  void loadUsage()
})
</script>

<template>
  <main class="limits-page">
    <div class="limits-inner">
      <header class="limits-header">
        <div class="limits-title-row">
          <button
            type="button"
            class="icon-btn"
            aria-label="Назад"
            @click="router.back()"
          >
            <ArrowLeft :size="20" />
          </button>
          <div class="limits-title-wrap">
            <h1>Лимиты моделей ИИ</h1>
            <p v-if="usage" class="limits-sub">
              <Clock :size="14" />
              <span>Сброс {{ resetLabel }} (00:00 PT · {{ usage.window_date_pt }})</span>
            </p>
          </div>
        </div>
        <button
          type="button"
          class="icon-btn"
          :disabled="loading"
          aria-label="Обновить"
          @click="loadUsage"
        >
          <RefreshCw :size="19" :class="{ 'spin-icon': loading }" />
        </button>
      </header>

      <div v-if="loading && !usage" class="limits-loading">
        <Loader2 :size="22" class="spin-icon" />
        <span>Загрузка статистики…</span>
      </div>

      <div v-else-if="usage" class="models-grid">
        <article
          v-for="item in usage.models"
          :key="item.model"
          class="model-card"
        >
          <div class="model-top">
            <div class="model-info">
              <div class="model-name">{{ item.display_name }}</div>
              <div class="model-cat">{{ item.category }}</div>
            </div>
            <span v-if="item.errors_429_today > 0" class="badge-429">
              <AlertTriangle :size="13" />
              <span>429: {{ item.errors_429_today }}</span>
            </span>
            <span v-else class="badge-ok">
              {{ remainingText(item) }}
            </span>
          </div>

          <div class="metric-row">
            <div class="metric-label">
              <span>Запросы за день (RPD)</span>
              <strong>{{ item.rpd_used }} / {{ item.rpd_limit ?? '∞' }}</strong>
            </div>
            <div class="bar-track">
              <div
                class="bar-fill"
                :class="barTone(item.rpd_used, item.rpd_limit)"
                :style="{ width: `${pct(item.rpd_used, item.rpd_limit)}%` }"
              />
            </div>
          </div>

          <div class="metric-pair">
            <div class="metric-row">
              <div class="metric-label">
                <span>В минуту (RPM)</span>
                <strong>{{ item.rpm_used }} / {{ item.rpm_limit ?? '∞' }}</strong>
              </div>
              <div class="bar-track">
                <div
                  class="bar-fill"
                  :class="barTone(item.rpm_used, item.rpm_limit)"
                  :style="{ width: `${pct(item.rpm_used, item.rpm_limit)}%` }"
                />
              </div>
            </div>

            <div class="metric-row">
              <div class="metric-label">
                <span>Токены / мин (TPM)</span>
                <strong>{{ formatTokens(item.tpm_used) }} / {{ item.tpm_limit ? formatTokens(item.tpm_limit) : '∞' }}</strong>
              </div>
              <div class="bar-track">
                <div
                  class="bar-fill"
                  :class="barTone(item.tpm_used, item.tpm_limit)"
                  :style="{ width: `${pct(item.tpm_used, item.tpm_limit)}%` }"
                />
              </div>
            </div>
          </div>

          <div class="model-foot">
            <Gauge :size="14" />
            <span>Токенов за день: {{ formatTokens(item.tokens_today) }}</span>
          </div>
        </article>
      </div>

      <p class="limits-note">
        Учитываются запросы, отправленные через «По полочкам». Вызовы тем же API-ключом из других приложений Google не передаёт через API.
      </p>
    </div>
  </main>
</template>

<style scoped>
.limits-page {
  flex: 1;
  min-height: 0;
  padding: 16px 14px 28px;
}

.limits-inner {
  max-width: 780px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.limits-header {
  position: sticky;
  top: 0;
  z-index: 26;
  margin: -16px -14px 0;
  padding: calc(var(--safe-top) + 12px) 14px 10px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  background: color-mix(in srgb, var(--bg-canvas) 90%, transparent);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
}

.limits-title-row {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.limits-title-wrap {
  min-width: 0;
}

.limits-title-wrap h1 {
  margin: 0;
  font-size: 1.35rem;
  font-weight: 600;
  letter-spacing: -0.015em;
}

.limits-sub {
  margin: 3px 0 0;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 0.86rem;
  color: var(--text-muted);
}

.icon-btn {
  width: 42px;
  height: 42px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

.icon-btn:hover:not(:disabled) {
  background: var(--bg-surface-hover);
  color: var(--text-primary);
}

.limits-loading {
  padding: 40px 16px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  color: var(--text-muted);
}

.models-grid {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.model-card {
  padding: 16px 18px;
  border-radius: var(--radius-lg);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.model-top {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}

.model-info {
  min-width: 0;
}

.model-name {
  font-size: 1.04rem;
  font-weight: 600;
  color: var(--text-primary);
}

.model-cat {
  margin-top: 2px;
  font-size: 0.84rem;
  color: var(--text-muted);
}

.badge-ok,
.badge-429 {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  border-radius: var(--radius-full);
  font-size: 0.78rem;
  font-weight: 500;
  white-space: nowrap;
  flex-shrink: 0;
}

.badge-ok {
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
}

.badge-429 {
  background: var(--status-danger-soft);
  color: var(--status-danger);
}

.metric-pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
}

@media (max-width: 480px) {
  .metric-pair {
    grid-template-columns: 1fr;
    gap: 12px;
  }
}

.metric-row {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.metric-label {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  font-size: 0.86rem;
  color: var(--text-secondary);
}

.metric-label strong {
  font-weight: 600;
  color: var(--text-primary);
  font-variant-numeric: tabular-nums;
}

.bar-track {
  height: 8px;
  border-radius: var(--radius-full);
  background: var(--bg-surface-muted);
  overflow: hidden;
}

.bar-fill {
  height: 100%;
  border-radius: var(--radius-full);
  transition: width 0.25s ease;
}

.bar--ok {
  background: var(--accent-primary);
}

.bar--warn {
  background: var(--status-warning);
}

.bar--danger {
  background: var(--status-danger);
}

.model-foot {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 0.82rem;
  color: var(--text-muted);
}

.limits-note {
  margin: 4px 4px 0;
  font-size: 0.82rem;
  line-height: 1.5;
  color: var(--text-muted);
}

.spin-icon {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}
</style>
