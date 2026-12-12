# GitShield — Architecture

This document explains how the GitShield backend is put together, the
data flow through the analysis pipeline, and what was adapted from the
reference project.

## Module map

```
backend/app/
├── main.py                # FastAPI factory, CORS, routers
├── config.py              # pydantic-settings; provider resolution; owner/name validation
├── api/
│   ├── dependencies.py    # FastAPI dependency providers (settings, github, service, stores)
│   └── routes/
│       ├── health.py      # GET /health
│       ├── github.py      # GET /github/repository
│       ├── analysis.py    # POST /analysis/start, GET /analysis/{id}
│       └── reports.py     # GET /reports, GET /reports/{id}
├── agents/                # Planner, Bug, Security, Quality, Dependency, Report agents
├── analyzers/             # Deterministic scanners (static, security, dependency)
├── github_integration/    # GitHubClient (httpx), GitHubRepository, FileFetcher
├── llm/                   # base (LLMProvider), gemini, groq, mock, factory, tasks
├── models/                # Pydantic domain models (Finding, Report, AnalysisRun, …)
├── schemas/               # API request/response DTOs
├── services/
│   ├── analysis_service.py# Pipeline orchestration
│   └── report_service.py  # Report construction + markdown rendering
├── storage/               # SQLite database + typed stores
└── utils/                 # logging (secret redaction), file filtering
```

## Data flow

```
                     ┌───────────────────────────────────────────────┐
                     │                 AnalysisService               │
                     └───────────────────────────────────────────────┘
        │
   1) fetch
   GitHubRepository ──► GitHubClient (httpx, token auth, rate-limit aware)
                        │
                        ├─ RepoMeta   (GET /repos/{o}/{n})
                        └─ BranchInfo (GET /repos/{o}/{n}/branches)
                        │
   2) files
                        FileFetcher ──► GET git/trees + GET contents (base64 → text)
                        │
   3) filter
                        utils.file_filter (by extension, size, count limits)
                        │
   4) plan
                        PlannerAgent ──► Plan(enabled_agents, focus_files)
                        │
   5) analyse (parallel-able, run sequentially for clarity)
                        BugDetectionAgent
                        SecurityAnalysisAgent
                        CodeQualityAgent
                        DependencyAnalysisAgent
                        │  each: LLM provider OR deterministic scanner fallback
   6) merge
                        dedupe_and_prioritize (stable key, severity rank, confidence)
                        │
   7) report
                        ReportGenerationAgent (narrative + recommendations)
                        │
   8) persist + render
                        ReportStore (SQLite) + render_markdown( reports/ )
```

## Provider abstraction

`llm/base.LLMProvider` is the single interface every AI backend implements:

```python
class LLMProvider(ABC):
    @abstractmethod
    def complete(self, system: str, user: str, *, max_tokens: int = 2048) -> LLMResult: ...
```

- **Gemini** (`llm/gemini.py`) — Generative Language REST API via httpx.
- **Groq** (`llm/groq.py`) — OpenAI-compatible `/chat/completions` via httpx.
- **Mock** (`llm/mock.py`) — offline; answers the same *task contract* using
  the deterministic analyzers.

`llm/factory.build_provider()` picks the concrete provider from settings and
**silently degrades to the mock provider** when no API key is configured, so
the app is always runnable.

### Task contract

Agents ask a provider to perform a named *task* and get back a single JSON
object. The user prompt ends with a fenced JSON payload:

```json
{"task": "security_analysis", "repo": {...}, "files": [...]}
```

The mock provider parses that payload and runs the matching deterministic
scanner; real providers are instructed (via `llm/tasks.SYSTEM_PROMPT`) to
return the same JSON shape. This keeps mock and real providers
interchangeable and makes the whole pipeline testable without network.

## Findings

`models.finding.Finding` is the canonical record. Key invariants:

- `detection_source` is `scanner`, `heuristic`, or `ai` — AI findings are
  always distinguishable from deterministic ones.
- `file_path` must be repository-relative (validated, traversal rejected).
- `line_number`, when present, points at a real line; agents drop findings
  that reference unknown paths (anti-hallucination).
- `confidence` (0–1) and `severity` (critical…info) drive prioritization.

## Security posture

- **Read-only**: the pipeline only performs GitHub `GET`s. No push, no
  mutation, no execution of repository code.
- **Token hygiene**: GitHub tokens and LLM keys are registered with the
  logging layer and redacted from every log record; they never appear in API
  responses.
- **Input validation**: owner/branch names are regex-validated before being
  interpolated into URLs; repository contents are treated as untrusted data
  and never executed.
- **Size limits**: `github_max_files` and `github_max_file_size_kb` cap the
  amount of code a single run will process.

## Storage

SQLite (standard library, WAL mode). Two tables:

- `analysis_runs` — one row per run (status, plan, report link, timing).
- `reports` — the serialized `Report` (JSON) plus the path to the rendered
  markdown.

No external database service is required, which keeps the footprint small on
the team's modest hardware.

## Attribution

This project adapts architectural patterns from the Apache-2.0
[devops-incident-agent](https://github.com/NotHarshhaa/devops-incident-agent):

| GitShield module | Adapted from (reference) |
| --- | --- |
| `config.py` (typed settings + effective-provider fallback) | `incident_agent/config.py` |
| `llm/base.py` (provider interface + deterministic fallback) | `incident_agent/llm/base.py` |
| `llm/gemini.py` (Gemini provider shape) | `incident_agent/llm/gemini.py` |
| `agents/planner.py` (plan-first orchestration) | `incident_agent/agent/planner.py` |
| `main.py` (FastAPI factory + router wiring) | `incident_agent/main.py` |
| `tests/` (mocked-provider, no-network style) | `incident_agent/tests/test_llm.py` |

Incident-specific logic (Prometheus, Alertmanager, Kubernetes, Jenkins, Loki
collectors; root-cause reasoning; LangGraph-style state machine) was **not**
copied. The LLM provider switch was narrowed to Gemini/Groq/mock, and the
analysis agents + deterministic scanners + report model are new for GitShield.
Apache-2.0 attribution is preserved in `LICENSE` and here.
