import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import path from 'path'
import { runnerBuild } from './runnerBuild.js'

const buildDate = new Intl.DateTimeFormat('sv-SE', {
  timeZone: 'Asia/Shanghai',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
}).format(new Date())

// Load the SDK's self-contained viewer only when a report is opened. The node
// supplies data, never a page containing executable code.
const reportTemplate = {
  name: 'midscene-report-template',
  resolveId(id) {
    if (id === 'virtual:midscene-report') return '\0' + id
  },
  async load(id) {
    if (id !== '\0virtual:midscene-report') return
    const { getReportTpl, getVersion } = await import('@midscene/core/utils')
    return `export const version = ${JSON.stringify(getVersion())}; export default ${JSON.stringify(getReportTpl())}`
  },
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [vue(), reportTemplate, runnerBuild(__dirname)],
  define: {
    __BUILD_DATE__: JSON.stringify(buildDate),
  },
  server: {
    host: '0.0.0.0',
    port: 5173,
    proxy: {
      // The specific worker endpoint must precede the generic Django proxy.
      '^/api/automation/worker/tasks/[0-9]+/vision/(?:[?].*)?$': {
        target: 'http://127.0.0.1:8001',
        changeOrigin: true,
        proxyTimeout: 610000,
      },
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
      '/mcp': {
        target: 'http://127.0.0.1:8011',
        changeOrigin: false,
      }
    }
  },
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
})
