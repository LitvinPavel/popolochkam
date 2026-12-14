import type { CapacitorConfig } from '@capacitor/cli'

const config: CapacitorConfig = {
  appId: 'ru.pvlitvin.popolochkam',
  appName: 'По полочкам',
  webDir: 'dist',
  server: {
    androidScheme: 'https'
  }
}

export default config
