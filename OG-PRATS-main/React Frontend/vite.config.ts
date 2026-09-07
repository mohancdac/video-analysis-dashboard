import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    host: '0.0.0.0',
    port: 8501,
    proxy: {
      // Forward same-origin /api/* requests to the real backend, server-side.
      // Do NOT rewrite/strip the path -- the backend's own routes are
      // mounted at /api/v1/... and expect that prefix intact.
      '/api': {
        target: 'http://10.244.0.148:8000',
        changeOrigin: true,
      },
    },
  },
})
