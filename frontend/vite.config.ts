import { fileURLToPath } from 'node:url'

import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

const DEFAULT_API_TARGET = 'http://localhost:8000'

// The SPA and the API share one origin. In development the Vite
// server proxies /api to the backend; set VITE_API_TARGET to point it somewhere else.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'VITE_')
  const apiTarget = process.env.VITE_API_TARGET ?? env.VITE_API_TARGET ?? DEFAULT_API_TARGET
  return {
    plugins: [react()],
    resolve: {
      alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
    },
    server: {
      port: 5173,
      strictPort: true,
      proxy: { '/api': { target: apiTarget, changeOrigin: false } },
    },
    build: {
      // The CSP is default-src 'self' with no data: fonts, so never inline assets.
      assetsInlineLimit: 0,
      sourcemap: false,
    },
  }
})
