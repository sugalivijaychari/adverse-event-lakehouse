import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// In dev, the browser talks only to Vite (port 5173); Vite forwards /api/* to the
// FastAPI backend, so the app never needs CORS or an absolute API URL.
// API_TARGET lets you point the dev proxy elsewhere (e.g. another port).
const apiTarget = process.env.API_TARGET || 'http://localhost:8000'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': { target: apiTarget, changeOrigin: true },
    },
  },
})
