import { defineConfig } from '@playwright/test'

const browserChannel = process.env.PLAYWRIGHT_CHANNEL
const localNode = process.platform === 'darwin' && process.execPath.startsWith('/opt/anaconda3/')
  ? `env DYLD_INSERT_LIBRARIES=/opt/anaconda3/lib/libsqlite3.3.53.4.dylib DYLD_FORCE_FLAT_NAMESPACE=1 "${process.execPath}"`
  : `"${process.execPath}"`

export default defineConfig({
  testDir: './e2e',
  fullyParallel: true,
  reporter: 'list',
  timeout: 30_000,
  use: {
    baseURL: 'http://127.0.0.1:4173',
    browserName: 'chromium',
    headless: true,
    launchOptions: browserChannel ? { channel: browserChannel } : {},
    trace: 'retain-on-failure',
  },
  webServer: {
    command: `${localNode} ./node_modules/vite/bin/vite.js --host 127.0.0.1 --port 4173 --strictPort`,
    url: 'http://127.0.0.1:4173',
    reuseExistingServer: !process.env.CI,
    timeout: 30_000,
  },
})
