import type { CapacitorConfig } from '@capacitor/cli'

const config: CapacitorConfig = {
  appId: 'ru.pvlitvin.popolochkam',
  appName: 'По полочкам',
  webDir: 'dist',
  server: {
    androidScheme: 'https'
  },
  plugins: {
    LocalNotifications: {
      smallIcon: 'ic_stat_popolochkam',
      iconColor: '#0284C7'
    }
  }
}

export default config
