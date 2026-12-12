/**
 * LogGuard types (TypeScript port into GitShield's testing frontend).
 *
 * Mirror the backend API DTOs in `backend/app/logguard/api/dto.py` and the
 * frozen response shapes in docs/logguard/LOGGUARD_API_CONTRACTS.md.
 * Read-only views of the wire format — no fields are added beyond what the
 * API returns.
 */

// --- GET /pipelines, /pipelines/{id} (PipelineDTO, matrix A8) -------------
export interface Pipeline {
  id: string
  name: string
  stages: string[]
  created_at: string
  updated_at: string
}

// --- GET /pipelines/{id}/health (PipelineHealthDTO, matrix A23) ----------
export interface PipelineHealth {
  pipeline_id: string
  status: string // "healthy" | "unknown" (frozen); incident-driven states TBD
  last_batch_time: string | null
  metrics: Record<string, number> // "<stage>_events"
}

// --- GET /incidents (IncidentSummaryDTO, matrix A10) ---------------------
export interface IncidentSummary {
  id: string
  pipeline_id: string
  batch_id: string
  detected_at: string
  status: string // open | closed | in_progress
  priority: string // low | medium | high | critical
  summary: string
}

// --- GET /incidents/{id} (IncidentDetailDTO, matrix A10/A15) ------------
export interface Evidence {
  id: string
  type: string // one of the 10 frozen evidence types
  description: string
  metrics: Record<string, unknown>
  timestamp: string
}

export interface Explanation {
  id: string
  title: string
  body: string
  confidence: number
  evidence_ids: string[]
}

export interface IncidentDetail {
  id: string
  pipeline_id: string
  batch_id: string
  detected_at: string
  status: string
  priority: string
  evidence: Evidence[]
  explanation: Explanation | null
}

// --- GET /incidents/{id}/root-cause (CP-16 RCA engine) ------------------
export interface RootCauseAnalysis {
  id: string
  incident_id: string
  category: string
  confidence: string // "confirmed" | "likely" | "suspected" | "unknown"
  title: string
  body: string
  affected_stages: string[]
  timeline: Array<{
    event: string
    timestamp: string
    description: string
  }>
  recommended_actions: string[]
  evidence_summary: Record<string, number>
  source: string // "adaptation_ai" | "ai" | "fallback"
  created_at: string
}

// --- GET /collectors (CollectorDTO, matrix A9) --------------------------
export interface Collector {
  id: string
  name: string
  type: string // "synthetic" | "vector"
  host: string
  metrics_endpoint: string
  api_endpoint: string | null
  last_seen: string | null
}

// --- GET /dashboard/summary (DashboardSummaryDTO) ------------------------
export interface DashboardSummary {
  total_incidents: number
  open_incidents: number
  high_priority: number
  last_update: string
}

// --- POST /telemetry/batches (BatchAcceptedDTO, matrix A11) -------------
export interface BatchAccepted {
  batch_id: string
  ingestion_time: string
  source: string
  source_id: string
  count: number
}

// --- POST /simulations/run (SimulationRunDTO) ------------------------------
export interface SimulationRun {
  simulation_id: string
  start_time: string
  status: string // "running"
}

/** Frozen `SimulationScenario` request shape (LOGGUARD_API_CONTRACTS.md §2).
 *  Stage names are sent as strings; the API coerces them to PipelineStage
 *  objects (matrix A7). Optional simulator controls mirror the backend model. */
export interface SimulationScenarioInput {
  name: string
  description: string
  stages: string[]
  loss_patterns: Record<string, number>
  intentional_filter?: boolean
  delay?: number | null
  duplicate_rate?: number | null
  out_of_order?: boolean
  dead_letter_rate?: number | null
  counter_reset?: boolean
}

const SIM_STAGES = ['collector', 'transmitter', 'processor', 'storage']

/** Canonical demo scenarios (Normal + S1–S10). Mirrors
 *  `backend/app/logguard/ingestion/scenarios.py` exactly (name, description, params). */
export const SIMULATION_SCENARIOS: SimulationScenarioInput[] = [
  {
    name: 'normal_baseline',
    description: 'No loss, no filtering, no delay at any stage',
    stages: SIM_STAGES,
    loss_patterns: {},
  },
  {
    name: 'collector_loss',
    description: '10% events lost at collector',
    stages: SIM_STAGES,
    loss_patterns: { collector: 0.1 },
  },
  {
    name: 'intentional_filtering',
    description: '15% of events intentionally filtered at processor',
    stages: SIM_STAGES,
    loss_patterns: { processor: 0.15 },
    intentional_filter: true,
  },
  {
    name: 'processing_delay',
    description: '300ms processing latency between processor and storage',
    stages: SIM_STAGES,
    loss_patterns: {},
    delay: 300,
  },
  {
    name: 'dead_letter_queue',
    description: '5% of events routed to dead-letter queue at processor',
    stages: SIM_STAGES,
    loss_patterns: {},
    dead_letter_rate: 0.05,
  },
  {
    name: 'duplicate_inflation',
    description: '7% duplicate events introduced at transmitter',
    stages: SIM_STAGES,
    loss_patterns: {},
    duplicate_rate: 0.07,
  },
  {
    name: 'counter_reset',
    description: 'Collector counter resets from 1000 to 0 mid-batch',
    stages: SIM_STAGES,
    loss_patterns: {},
    counter_reset: true,
  },
  {
    name: 'out_of_order',
    description: 'Event timestamps arrive non-monotonically at processor',
    stages: SIM_STAGES,
    loss_patterns: {},
    out_of_order: true,
  },
  {
    name: 'multi_stage_loss',
    description: '10% loss at collector and 10% of remaining lost at transmitter',
    stages: SIM_STAGES,
    loss_patterns: { collector: 0.1, transmitter: 0.1 },
  },
  {
    name: 'processing_loss',
    description: "6% events lost at processor (adjusted from spec's 5% boundary case)",
    stages: SIM_STAGES,
    loss_patterns: { processor: 0.06 },
  },
  {
    name: 'transmission_loss',
    description: "6% events lost at transmitter (adjusted from spec's 5% boundary case)",
    stages: SIM_STAGES,
    loss_patterns: { transmitter: 0.06 },
  },
]

export type Severity = 'low' | 'medium' | 'high' | 'critical'
