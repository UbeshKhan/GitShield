# GitShield Frontend

GitShield web dashboard. Two feature areas, one app:

- **Code security** — repository analysis, findings, reports (existing pages).
- **Log security (LogGuard)** — pipeline health, incidents, evidence, security
  prioritization, and the simulator trigger, under `src/features/log-security/`.

The LogGuard feature is a first-class module of GitShield (not a separate app).
It talks to the unified backend: the frozen `/api/v1` LogGuard contract and
the GitShield analysis endpoints live on the same FastAPI service.

## Layout

```
src/
  config/api.js            VITE_API_BASE_URL (backend origin)
  pages/                  GitShield pages (Dashboard, Analysis, Findings, …)
  components/             shared GitShield components
  features/
    log-security/
      pages/LogSecurity.jsx      the LogGuard dashboard page (route /log-security)
      components/               dashboard, incidents, simulator, collectors, …
      services/api.ts           frozen /api/v1 client
      lib/security.ts           stage-criticality prioritization (display only)
      types.ts                  wire-format types (mirror backend DTOs)
```

Run with the backend on `:8000` by default, or set `VITE_API_BASE_URL`.
