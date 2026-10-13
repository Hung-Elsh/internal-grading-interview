import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // Same-origin API calls so httpOnly SameSite=Strict cookies work in dev.
    proxy: {
      '/api': 'http://localhost:8000',
    },
  },
  build: {
    outDir: 'build',
  },
})
