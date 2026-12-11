# GitShield — Temporary Testing Frontend

This folder contains a **temporary testing dashboard** for the GitShield
code-analysis backend. It exists so the backend can be exercised and demoed in a
browser. It is **not** the production frontend.

> Everything in this folder is self-contained and independently removable. It
> has **zero** coupling to the backend source, the existing `frontend/` folder,
> git remotes, or the backend `requirements.txt`.

## Why it exists

The GitShield backend (FastAPI) exposes endpoints for starting GitHub
repository analyses and retrieving the resulting findings and reports. This
dashboard lets you:

- Start an analysis of a public GitHub repository (by URL).
- Watch the analysis run, with live polling of its real status.
- Browse the findings (filterable by severity).
- List and inspect generated reports.
- See backend + AI-provider status information.

It is intentionally lightweight and beginner-friendly.

## Tech stack

- [React](https://react.dev) + [Vite](https://vitejs.dev) (JavaScript, not TypeScript)
- [Tailwind CSS](https://tailwindcss.com) for styling (dark developer-tool theme)
- [lucide-react](https://lucide.dev) for icons
- Plain `fetch` via a small centralized API service (`src/services/api.js`)
- [react-router-dom](https://reacttraining.com) for the six pages

No build-time backend coupling: the frontend talks to the running backend over
HTTP (CORS), not through a dev-server proxy.

## Prerequisites

- Node.js 18+ (tested with Node 24) and npm
- The GitShield backend running (see below)

## Installation

From this folder:

```powershell
cd "Testing Frontend"
npm install
```

## Configuration (backend connection)

By default the dashboard talks to **`http://localhost:8000`**. To point it at a
different backend, copy the example env file and set the URL:

```powershell
cd "Testing Frontend"
Copy-Item .env.example .env.local
```

Then edit `.env.local` (which is gitignored):

```
VITE_API_BASE_URL=http://localhost:8000
```

> Vite only reads `VITE_*` variables at build/start time. If you add or change
> `.env.local`, restart the dev server so the new value takes effect.

The default `http://localhost:8000` is in the backend's allowed CORS origins, so
a same-machine dev server works out of the box.

## Running the backend

From the repository root (requires a virtualenv with the backend deps):

```powershell
cd C:\Projects\GitShield
.venv\Scripts\python.exe -m uvicorn app.main:app --reload --app-dir backend --port 8000
```

(You can also use the documented command
`uvicorn app.main:app --reload --app-dir backend` if `uvicorn` is on your PATH.
Set `GITHUB_TOKEN` in the environment for private repos; public repos work
without it.)

Verify it is up:

```powershell
curl http://localhost:8000/health
```

## Running the frontend

From this folder:

```powershell
cd "Testing Frontend"
npm run dev
```

Vite prints the local URL — open **http://localhost:5173** in a browser.

## Available pages

| Page | Route | What it does |
| --- | --- | --- |
| Dashboard | `/` | Backend status, total analyses / findings / criticals, recent analyses, quick start. |
| Repository Analysis | `/analysis/new` | Paste a GitHub URL + optional branch; starts an analysis. |
| Analysis Progress | `/analysis/:id` | Live status via polling; links to findings when complete. |
| Findings | `/findings` | A report's findings in a table with severity filters. |
| Reports | `/reports` | List of reports with expandable details. |
| Settings | `/settings` | Backend + AI-provider info (informational only). |

## What a typical test flow looks like

1. Open the **Dashboard** — the header pill should read
   "Backend online · mock" (or your configured provider).
2. Go to **Repository Analysis** and paste a public repo, e.g.
   `https://github.com/NotHarshhaa/devops-incident-agent`, then **Start analysis**.
3. You land on **Analysis Progress**, which polls until the backend reports the
   run complete. **View findings** becomes available once (and only once) the
   backend confirms completion and returns a report id.
4. Open **Findings** to see the table and try the severity filters.
5. Open **Reports** to see the generated report, then **Settings** for provider info.

## Known limitations

- **Direct CORS connection.** The browser calls the backend directly; there is
  no dev-server proxy. A non-localhost backend must allow this origin in its
  CORS config.
- **Polling, not websockets.** Progress updates arrive by polling
  `GET /analysis/{id}` every 2.5 s and stop after ~5 minutes (a "Resume
  polling" control is offered).
- **No authentication UI.** GitHub tokens live only in the backend environment.
  The dashboard never asks for, sends, or stores them.
- **Reports are read-only.** You can view findings but not delete or edit
  reports from here.
- **Progress bar is indeterminate.** The UI shows that work is in progress; it
  does not and cannot invent a percentage.

## Removing the temporary frontend

Because this folder is fully self-contained, you can delete the whole thing
with no impact on the backend:

```powershell
cd C:\Projects\GitShield
Remove-Item -Recurse -Force ".\Testing Frontend"
```

- The backend does not import anything from this folder.
- No frontend packages are added to `requirements.txt` /
  `requirements-dev.txt`.
- The nested `.gitignore` keeps `node_modules/`, `dist/`, and `.env*` local.

The folder can simply be deleted at any time; nothing else references it.
