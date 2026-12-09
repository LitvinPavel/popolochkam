<script setup lang="ts">
import { RouterLink } from 'vue-router'
import { ArrowRight, Mic, Sparkles, Users, WifiOff } from 'lucide-vue-next'
import AppLogo from '@/components/common/AppLogo.vue'
import FaqAssistant from '@/components/common/FaqAssistant.vue'

const FEATURES = [
  {
    icon: Mic,
    title: 'Голос и текст в одно касание',
    text: 'Надиктуйте мысль на ходу — даже длинные записи аккуратно нарежутся по паузам и превратятся в чёткую карточку.'
  },
  {
    icon: WifiOff,
    title: 'Работает без интернета',
    text: 'Заметки сохраняются локально в браузере и автоматически улетают на сервер, как только возвращается связь.'
  },
  {
    icon: Sparkles,
    title: 'AI без лишних выдумок',
    text: 'Yandex SpeechKit + GigaChat-3-Ultra выделяют суть, задачи, теги и сроки, опираясь только на ваши слова.'
  },
  {
    icon: Users,
    title: 'Общие пространства',
    text: 'Делитесь списками покупок и задачами с семьёй или командой по ссылке-приглашению с историей действий.'
  }
]
</script>

<template>
  <main class="preview-page">
    <section class="hero-card">
      <div class="hero-badge">
        <AppLogo :size="36" />
        <span class="hero-badge-text">Second Brain · Голос и заметки</span>
      </div>

      <h1 class="hero-title">Говорите свободно — AI разложит мысли по полочкам</h1>
      <p class="hero-subtitle">
        Фиксируйте идеи, поручения и списки голосом или текстом. Приложение расшифрует запись,
        выделит задачи, подберёт теги и сохранит всё даже в офлайне.
      </p>

      <div class="hero-actions">
        <RouterLink to="/login" class="cta-primary">
          <span>Войти в приложение</span>
          <ArrowRight :size="17" />
        </RouterLink>
        <RouterLink :to="{ path: '/login', query: { mode: 'register' } }" class="cta-secondary">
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

    <section class="faq-section">
      <header class="faq-section-head">
        <Sparkles :size="18" class="faq-head-icon" />
        <div>
          <h2 class="faq-section-title">Спросите помощника о «По полочкам»</h2>
          <p class="faq-section-subtitle">
            Отвечает на основе базы знаний приложения: о возможностях, офлайне, AI и общих пространствах
          </p>
        </div>
      </header>

      <FaqAssistant />
    </section>
  </main>
</template>

<style scoped>
.preview-page {
  max-width: 920px;
  margin: 0 auto;
  padding: 24px 16px 40px;
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.hero-card {
  padding: 28px 24px;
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
  gap: 14px;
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
  font-size: clamp(1.45rem, 3vw, 2rem);
  line-height: 1.2;
  font-weight: 800;
  letter-spacing: -0.02em;
  color: var(--text-primary);
}

.hero-subtitle {
  margin: 0;
  max-width: 660px;
  font-size: 0.98rem;
  line-height: 1.55;
  color: var(--text-secondary);
}

.hero-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  padding-top: 6px;
}

.cta-primary {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 11px 18px;
  border-radius: var(--radius-md);
  background: var(--accent-primary);
  color: var(--text-on-accent);
  text-decoration: none;
  font-size: 0.94rem;
  font-weight: 600;
}

.cta-secondary {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 11px 18px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-strong);
  background: var(--bg-surface);
  color: var(--text-primary);
  text-decoration: none;
  font-size: 0.94rem;
  font-weight: 600;
}

.cta-secondary:hover {
  background: var(--bg-surface-hover);
}

.features-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
  gap: 12px;
}

.feature-card {
  padding: 16px;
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
}

.feature-title {
  margin: 0;
  font-size: 0.98rem;
  font-weight: 700;
}

.feature-text {
  margin: 0;
  font-size: 0.85rem;
  line-height: 1.5;
  color: var(--text-secondary);
}

.faq-section {
  padding: 20px;
  border-radius: var(--radius-lg);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.faq-section-head {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}

.faq-head-icon {
  color: var(--accent-primary);
  margin-top: 2px;
  flex-shrink: 0;
}

.faq-section-title {
  margin: 0;
  font-size: 1.08rem;
  font-weight: 700;
}

.faq-section-subtitle {
  margin: 2px 0 0;
  font-size: 0.84rem;
  color: var(--text-secondary);
}

@media (max-width: 520px) {
  .hero-card {
    padding: 20px 16px;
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
