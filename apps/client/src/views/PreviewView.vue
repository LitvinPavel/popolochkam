<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { RouterLink } from 'vue-router'
import {
  ArrowRight,
  Download,
  ListChecks,
  Mic,
  PlusSquare,
  Send,
  Share,
  Smartphone,
  Sparkles,
  Users,
  WifiOff
} from 'lucide-vue-next'
import AppLogo from '@/components/common/AppLogo.vue'
import FaqAssistant from '@/components/common/FaqAssistant.vue'
import { resolveAbsoluteApkUrl, useApkUpdate } from '@/composables/useApkUpdate'

const { latestApkVersion, latestApkUrl, checkForApkUpdate } = useApkUpdate()

const configuredApkUrl = (import.meta.env.VITE_ANDROID_APK_URL || '/downloads/popolochkam.apk').trim()
const apkDownloadUrl = computed(() => resolveAbsoluteApkUrl(latestApkUrl.value || configuredApkUrl))

const FEATURES = [
  {
    icon: Mic,
    title: 'Голос и текст без рутины',
    text: 'Говорите как думаете — хоть длинным потоком мыслей. ИИ сам расшифрует речь, придумает заголовок, выделит дела, идеи и сроки.'
  },
  {
    icon: Sparkles,
    title: 'Умный ассистент и обзор недели',
    text: 'Спрашивайте у ассистента своими словами — голосом или текстом. Он найдёт нужное по смыслу, даст ссылки на заметки и соберёт сводку за неделю.'
  },
  {
    icon: WifiOff,
    title: 'Работает офлайн и не теряет мысли',
    text: 'Записывайте в метро, в самолёте или за городом. Всё сохранится на устройстве и автоматически синхронизируется при появлении сети.'
  },
  {
    icon: ListChecks,
    title: 'Помнит контекст и дополняет старое',
    text: 'Скажите «добавь молоко в список покупок» — пункт попадёт в нужную заметку, а связанные темы объединятся в хронологию.'
  },
  {
    icon: Users,
    title: 'Общие пространства с близкими',
    text: 'Создайте общее пространство для семьи, ремонта или поездок и пригласите близких по ссылке — каждый видит обновления и отмечает дела.'
  },
  {
    icon: Send,
    title: 'Telegram, Apple Shortcuts и экспорт',
    text: 'Пересылайте голосовые и текст прямо в Telegram-бота, диктуйте через быструю команду на iPhone и выгружайте заметки в удобном формате.'
  }
]

onMounted(() => {
  void checkForApkUpdate()
})
</script>

<template>
  <main class="preview-page">
    <section class="preview-workspace" aria-label="Обзор возможностей и помощник">
      <FaqAssistant variant="page">
        <template #intro>
          <div class="preview-intro">
            <section class="hero-card">
              <div class="hero-badge">
                <AppLogo :size="32" />
                <span class="hero-badge-text">По полочкам · Умные заметки и дела</span>
              </div>

              <h1 class="hero-title">Надиктуйте мысль на бегу — получите готовый список дел</h1>
              <p class="hero-subtitle">
                Не нужно раскладывать заметки по папкам вручную. Запишите голос или пару строк текста,
                а приложение само расшифрует речь, выделит главное, соберёт задачи и напомнит о важном.
              </p>

              <div class="hero-actions">
                <RouterLink to="/login" class="cta-primary">
                  <span>Войти в приложение</span>
                  <ArrowRight :size="17" />
                </RouterLink>
                <RouterLink
                  :to="{ path: '/login', query: { mode: 'register' } }"
                  class="cta-secondary"
                >
                  Создать аккаунт
                </RouterLink>
              </div>
            </section>

            <section class="features-grid" aria-label="Ключевые возможности">
              <article v-for="feat in FEATURES" :key="feat.title" class="feature-card">
                <div class="feature-icon-wrap">
                  <component :is="feat.icon" :size="18" />
                </div>
                <h2 class="feature-title">{{ feat.title }}</h2>
                <p class="feature-text">{{ feat.text }}</p>
              </article>
            </section>

            <section class="platforms-grid" aria-label="Установка на телефон">
              <article class="platform-card">
                <div class="platform-head">
                  <div class="feature-icon-wrap">
                    <Smartphone :size="18" />
                  </div>
                  <div>
                    <h2 class="platform-title">Приложение для Android</h2>
                    <span v-if="latestApkVersion" class="platform-badge">
                      Версия v{{ latestApkVersion }}
                    </span>
                  </div>
                </div>
                <p class="platform-text">
                  Отдельное приложение с быстрым виджетом на рабочий стол (запись дела или идеи в
                  одно касание), локальными напоминаниями и офлайн-очередью.
                </p>
                <div class="platform-actions">
                  <a
                    :href="apkDownloadUrl"
                    download="popolochkam.apk"
                    class="platform-download-btn"
                  >
                    <Download :size="16" />
                    <span>Скачать APK для Android</span>
                  </a>
                  <span class="platform-hint">
                    Если Android спросит, разрешите установку приложений из браузера.
                  </span>
                </div>
              </article>

              <article class="platform-card">
                <div class="platform-head">
                  <div class="feature-icon-wrap">
                    <PlusSquare :size="18" />
                  </div>
                  <div>
                    <h2 class="platform-title">На iPhone и iPad как приложение</h2>
                    <span class="platform-badge">Без App Store · за 10 секунд</span>
                  </div>
                </div>
                <p class="platform-text">
                  Веб-версия «По полочкам» ставится на экран «Домой» (PWA) и работает как обычное
                  приложение — без адресной строки, со своей иконкой и офлайн-доступом:
                </p>
                <ol class="ios-steps">
                  <li>Откройте этот сайт в браузере <strong>Safari</strong>.</li>
                  <li>
                    Нажмите кнопку <strong>«Поделиться»</strong>
                    <Share :size="13" class="inline-share-icon" /> внизу экрана.
                  </li>
                  <li>Выберите <strong>«На экран «Домой»»</strong> и нажмите <strong>«Добавить»</strong>.</li>
                </ol>
              </article>
            </section>
          </div>
        </template>
      </FaqAssistant>
    </section>
  </main>
</template>

<style scoped>
.preview-page {
  width: 100%;
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: var(--bg-canvas);
}

.preview-workspace {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
  overflow: hidden;
  background: var(--bg-canvas);
}

.preview-intro {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.hero-card {
  padding: 24px 20px;
  border-radius: var(--radius-lg);
  border: 1px solid var(--border-subtle);
  background: linear-gradient(
    145deg,
    color-mix(in srgb, var(--accent-primary-soft) 65%, var(--bg-surface)) 0%,
    var(--bg-surface) 60%
  );
  box-shadow: var(--shadow-sm);
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.hero-badge {
  display: inline-flex;
  align-items: center;
  gap: 10px;
}

.hero-badge-text {
  font-size: 0.82rem;
  font-weight: 600;
  color: var(--accent-primary-text);
  letter-spacing: 0.02em;
}

.hero-title {
  margin: 0;
  font-size: clamp(1.35rem, 2.8vw, 1.85rem);
  line-height: 1.2;
  font-weight: 800;
  letter-spacing: -0.02em;
  color: var(--text-primary);
}

.hero-subtitle {
  margin: 0;
  max-width: 660px;
  font-size: 0.94rem;
  line-height: 1.55;
  color: var(--text-secondary);
}

.hero-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  padding-top: 4px;
}

.cta-primary {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 10px 16px;
  border-radius: var(--radius-md);
  background: var(--accent-primary);
  color: var(--text-on-accent);
  text-decoration: none;
  font-size: 0.9rem;
  font-weight: 600;
}

.cta-secondary {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 10px 16px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-strong);
  background: var(--bg-surface);
  color: var(--text-primary);
  text-decoration: none;
  font-size: 0.9rem;
  font-weight: 600;
}

.cta-secondary:hover {
  background: var(--bg-surface-hover);
}

.features-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 10px;
}

.feature-card {
  padding: 15px;
  border-radius: var(--radius-lg);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.feature-icon-wrap {
  width: 34px;
  height: 34px;
  border-radius: var(--radius-md);
  background: var(--accent-primary-soft);
  color: var(--accent-primary-text);
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

.feature-title {
  margin: 0;
  font-size: 0.95rem;
  font-weight: 700;
}

.feature-text {
  margin: 0;
  font-size: 0.83rem;
  line-height: 1.5;
  color: var(--text-secondary);
}

.platforms-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  gap: 10px;
}

.platform-card {
  padding: 16px;
  border-radius: var(--radius-lg);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.platform-head {
  display: flex;
  align-items: center;
  gap: 10px;
}

.platform-title {
  margin: 0;
  font-size: 0.98rem;
  font-weight: 700;
  line-height: 1.25;
}

.platform-badge {
  display: inline-block;
  margin-top: 2px;
  font-size: 0.75rem;
  font-weight: 600;
  color: var(--accent-primary-text);
}

.platform-text {
  margin: 0;
  font-size: 0.84rem;
  line-height: 1.5;
  color: var(--text-secondary);
}

.platform-actions {
  margin-top: auto;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.platform-download-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 9px 14px;
  border-radius: var(--radius-md);
  background: var(--accent-primary);
  color: var(--text-on-accent);
  text-decoration: none;
  font-size: 0.86rem;
  font-weight: 600;
}

.platform-hint {
  font-size: 0.76rem;
  line-height: 1.4;
  color: var(--text-muted);
}

.ios-steps {
  margin: 0;
  padding-left: 18px;
  display: flex;
  flex-direction: column;
  gap: 5px;
  font-size: 0.83rem;
  line-height: 1.45;
  color: var(--text-primary);
}

.inline-share-icon {
  display: inline-block;
  vertical-align: -2px;
  margin: 0 2px;
  color: var(--accent-primary-text);
}

@media (max-width: 520px) {
  .hero-card {
    padding: 18px 16px;
  }

  .hero-actions {
    flex-direction: column;
  }

  .cta-primary,
  .cta-secondary {
    width: 100%;
  }
}
</style>
