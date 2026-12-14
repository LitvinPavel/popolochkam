import { readFileSync } from 'node:fs'
import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { VitePWA } from 'vite-plugin-pwa'

const isCapacitorBuild = process.env.VITE_CAPACITOR === 'true'
const pkg = JSON.parse(readFileSync(new URL('./package.json', import.meta.url), 'utf8')) as {
  version?: string
}

export default defineConfig({
  define: {
    __APP_VERSION__: JSON.stringify(pkg.version ?? '0.1.0')
  },
  plugins: [
    vue(),
    ...(!isCapacitorBuild
      ? [
          VitePWA({
            registerType: 'prompt',
            injectRegister: null,
            includeAssets: ['logo.png', 'pwa-192x192.png', 'pwa-512x512.png', 'apple-touch-icon.png'],
            manifest: {
              name: 'По полочкам',
              short_name: 'По полочкам',
              description: 'Offline-first голосовые заметки и Second Brain',
              theme_color: '#090C10',
              background_color: '#090C10',
              display: 'standalone',
              start_url: '/',
              icons: [
                {
                  src: '/pwa-192x192.png',
                  sizes: '192x192',
                  type: 'image/png',
                  purpose: 'any'
                },
                {
                  src: '/pwa-512x512.png',
                  sizes: '512x512',
                  type: 'image/png',
                  purpose: 'any maskable'
                }
              ],
              shortcuts: [
                {
                  name: 'Записать голос',
                  short_name: 'Голос',
                  description: 'Мгновенно начать голосовую запись',
                  url: '/?record=1',
                  icons: [{ src: '/pwa-192x192.png', sizes: '192x192', type: 'image/png' }]
                },
                {
                  name: 'Написать заметку',
                  short_name: 'Текст',
                  description: 'Открыть быстрый текстовый ввод',
                  url: '/?mode=text',
                  icons: [{ src: '/pwa-192x192.png', sizes: '192x192', type: 'image/png' }]
                },
                {
                  name: 'Полочки',
                  short_name: 'Полочки',
                  description: 'Открыть список заметок',
                  url: '/inbox',
                  icons: [{ src: '/pwa-192x192.png', sizes: '192x192', type: 'image/png' }]
                }
              ]
            },
            workbox: {
              globPatterns: ['**/*.{js,css,html,svg,ico,png,woff2}'],
              cleanupOutdatedCaches: true,
              navigateFallback: '/index.html',
              runtimeCaching: [
                {
                  urlPattern: /\/api\/.*/,
                  handler: 'NetworkOnly'
                }
              ]
            }
          })
        ]
      : [])
  ],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url))
    }
  },
  server: {
    port: 5173,
    host: true,
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true
      }
    }
  }
})
