import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { VitePWA } from 'vite-plugin-pwa'

const isCapacitorBuild = process.env.VITE_CAPACITOR === 'true'

export default defineConfig({
  plugins: [
    vue(),
    ...(!isCapacitorBuild
      ? [
          VitePWA({
            registerType: 'prompt',
            injectRegister: null,
            includeAssets: ['favicon.svg'],
            manifest: {
              name: 'По полочкам',
              short_name: 'По полочкам',
              description: 'Offline-first голосовые заметки и Second Brain',
              theme_color: '#1b73e8',
              background_color: '#f6f8fc',
              display: 'standalone',
              start_url: '/',
              icons: [
                {
                  src: '/favicon.svg',
                  sizes: 'any',
                  type: 'image/svg+xml',
                  purpose: 'any maskable'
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
