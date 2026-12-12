# LogGuard 48‑Hour Execution Plan

This plan outlines a realistic 48‑hour hackathon schedule for building LogGuard. The goal is a working end‑to‑end MVP with a dashboard, detection engine, simulator, and real Vector collector integration. The final two hours are reserved for demo preparation and bug fixes.

## Team Assumptions & Parallel Work Model
- **Person 1 (Ingestion, Normalizer, Simulator & Vector)**
- **Person 2 (Detection Engine & Algorithms)**
- **Person 3 (AI Explanation & Security Layer)**
- **Person 4 (Frontend, API Integration & Testing)**

### Parallelization Strategy (No Waiting on Detection Engine)
In Phase 1 (Hour 1–6), the team freezes the **Shared Telemetry and Incident JSON Contracts**. This allows Person 4 (Frontend) and Person 3 (AI) to build against mock fixtures and static evidence payloads immediately, without waiting for Person 2 to finish all 10 detection algorithms.

---

## Phase 1: Foundation & Shared Contracts (Hours 1–6)

| Time | Task | Owner |
|------|------|-------|
| 0–1 | Setup git repository, create Dockerfile, docker‑compose, install dependencies. | All |
| 1–2 | Define Pydantic models (TelemetryBatch, Pipeline, Incident, etc.) & freeze JSON contracts. | Person 1, Person 2 |
| 2–3 | Create SQLite database schema and migration scripts. | Person 1 |
| 3–4 | Implement FastAPI skeleton with routers for all API endpoints. | Person 3 |
| 4–5 | Write ingestion module that accepts batches and stores events. | Person 1 |
| 5–6 | Normalizer module: parse incoming payloads into `TelemetryEvent`. | Person 1 |

**Milestone 1:** Working ingestion pipeline and frozen API contracts.

---

## Phase 2: Simulator (Hours 6–12)

| Time | Task | Owner |
|------|------|-------|
| 6–7 | Implement `simulator.py` with base batch generation. | Person 1 |
| 7–9 | Add loss patterns, filtering, delays, dead letters, duplicates, out‑of‑order events. | Person 1 |
| 9–10 | Create ten simulation scenarios (S1–S10). | Person 1 |
| 10–11 | Run simulations and validate generated batches. | Person 1, Person 2 |
| 11–12 | Document expected evidence for each scenario. | Person 1 |

**Milestone 2:** Ten simulated disappearance scenarios generate correct `TelemetryBatch` outputs.

---

## Phase 3: Detection Engine (Hours 12–24)

| Time | Task | Owner |
|------|------|-------|
| 12–14 | Implement core detection engine skeleton with configurable thresholds. | Person 2 |
| 14–18 | Write algorithms 1‑5 (collection loss, transmission loss, processing loss, intentional filtering, processing delays with false-positive checks). | Person 2 |
| 18–20 | Write algorithms 6‑10 (dead letter, duplicate inflation, counter reset, out‑of‑order, multi‑stage). | Person 2 |
| 20–22 | Test each algorithm against simulator scenarios S1‑S10. | Person 2, Person 1 |
| 22–24 | Persist incidents and evidence to DB. | Person 2 |

**Milestone 3:** All ten detection algorithms produce correct evidence for each scenario.

---

## Phase 4: AI Explanation & Security (Hours 24–34)

| Time | Task | Owner |
|------|------|-------|
| 24–26 | Implement `ai_explainer.py` with Groq client. | Person 3 |
| 26–28 | Define strict input/output contract for Groq prompts. | Person 3 |
| 28–30 | Add security layer: UUIDv4 API auth, rate limiting, input validation. | Person 3 |
| 30–32 | Write unit tests for security modules. | Person 3 |
| 32–34 | Implement deterministic fallback explanation. | Person 3 |
| 34–36 | Integrate AI explainer with detection engine. | Person 3, Person 2 |

**Milestone 4:** AI explanations generated and stored; security hardening complete.

---

## Phase 5: Frontend, Dashboard & Vector Integration (Hours 34–46)

| Time | Task | Owner |
|------|------|-------|
| 34–38 | Scaffold React app (Vite + Tailwind), build incident list and dashboard summary using shared contracts / mock fixtures. | Person 4 |
| 38–42 | Connect React frontend to live backend APIs (incidents, pipelines, simulations). | Person 4 |
| 42–46 | **Vector Collector Integration**: Configure local Vector container (`vector.toml`), scrape Prometheus metrics (port 9598), and feed into ingestion normalizer. | Person 1 |

**Milestone 5:** Working dashboard connected to backend APIs, plus real Vector collector integration verified.

---

## Phase 6: Deployment & Demo Preparation (Hours 46–48)

| Time | Task | Owner |
|------|------|-------|
| 46–47 | Run full test suite; fix critical bugs. | All |
| 47–48 | Prepare demo script; record walkthrough; polish UI. | All |
| 48 | **Submit final deliverable** – repository, documentation, demo video. | All |

---

## Key Milestones

| Hour | Milestone | Success Criterion |
|------|-----------|------------------|
| 6 | Foundation & Contracts | Ingestion working, contracts frozen. |
| 12 | Simulator complete | 10 scenarios generate correct evidence. |
| 24 | Detection complete | 10 algorithms verified with threshold checks. |
| 34 | AI + Security complete | Explanations generated and stored. |
| 46 | Frontend + Vector complete | Dashboard renders live data; Vector scraping works. |
| 48 | MVP submitted | End‑to‑end demo works. |

---

## Critical Path & Dependencies
1. **Ingestion → Simulator → Detection → AI** (Person 1, Person 2, Person 3).
2. **Frontend** (Person 4) works in parallel using frozen JSON mock fixtures during Phase 1–3, then hooks up live APIs in Phase 5.
3. **Vector Integration** (Person 1) is executed in Phase 5 immediately following simulator validation (planned MVP component, not optional).

---

*This plan prioritizes delivering a complete, robust MVP with simulator validation, detection, AI explanations, dashboard visualization, and real Vector collector integration.*