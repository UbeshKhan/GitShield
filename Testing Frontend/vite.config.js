import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Vite dev server. The backend is a separate server (default http://localhost:8000).
// We do NOT proxy — the frontend talks to the backend directly with fetch,
// relying on the backend's CORS middleware. This keeps the setup explicit
// and easy to point at any backend host via VITE_API_BASE_URL.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
  },
  // Unit tests (vitest) for the LogGuard feature port.
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.js'],
    include: ['src/**/*.test.{js,jsx,ts,tsx}'],
  },
})
