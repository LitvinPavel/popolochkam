<script setup lang="ts">
import { RouterLink } from 'vue-router'
import { ArrowRight, ListChecks, Mic, Users, WifiOff } from 'lucide-vue-next'
import AppLogo from '@/components/common/AppLogo.vue'
import FaqAssistant from '@/components/common/FaqAssistant.vue'

const FEATURES = [
  {
    icon: Mic,
    title: 'Свободная речь вместо скучных форм',
    text: 'Говорите как думаете — хоть длинным потоком мыслей. Не нужно выбирать папки и заполнять поля вручную: запись сама превратится в понятную карточку с заголовком, списком дел и датой.'
  },
  {
    icon: WifiOff,
    title: 'Не теряет мысли даже без интернета',
    text: 'Записывайте в метро, в самолёте или за городом. Всё надёжно сохранится на вашем устройстве и автоматически отправится, как только появится связь.'
  },
  {
    icon: ListChecks,
    title: 'Помнит за вас и дополняет старое',
    text: 'Скажите «добавь молоко в список покупок» — и новый пункт попадёт прямо в нужную заметку, а не потеряется среди десятков новых записей.'
  },
  {
    icon: Users,
    title: 'Общие списки с семьёй и близкими',
    text: 'Создайте общее пространство для дома, поездок или работы и отправьте ссылку близким. Каждый сможет отмечать выполненные дела и видеть обновления.'
  }
]
</script>

<template>
  <main class="preview-page">
    <section class="hero-card">
      <div class="hero-badge">
        <AppLogo :size="36" />
        <span class="hero-badge-text">По полочкам · Умные заметки</span>
      </div>

      <h1 class="hero-title">Надиктуйте мысль на бегу — получите готовый список дел</h1>
      <p class="hero-subtitle">
        Не нужно ничего раскладывать вручную. Просто запишите голос или пару строк текста, а
        приложение само расшифрует речь, выделит главное, соберёт задачи и напомнит о важном.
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

    <section class="faq-section" aria-label="Вопросы и ответы">
      <FaqAssistant variant="embedded" />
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
  display: flex;
  flex-direction: column;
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
