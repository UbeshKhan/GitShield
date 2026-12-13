// Central place for the configured API base URL.
//
// Vite exposes any variable prefixed with VITE_ on `import.meta.env`.
// `.env.example` documents VITE_API_BASE_URL; a local .env (gitignored) can
// override it. We default to the standard dev port so the app works even
// before you create a .env file.

export const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'

// Whether we're pointing at the default dev backend (informational only).
export const isDefaultBackend = API_BASE_URL === 'http://localhost:8000'
