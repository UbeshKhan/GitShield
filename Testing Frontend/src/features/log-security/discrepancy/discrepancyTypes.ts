/**
 * CP-15 pipeline discrepancy view types.
 *
 * Mirror `backend/app/logguard/detection/discrepancy/views.py` and the
 * read-only endpoints built by `discrepancy/router.py`
 * (`/api/v1/pipeline-discrepancies`). No field is added beyond what the API
 * returns.
 */

export type DiscrepancyState = 'confirmed' | 'suspected' | 'insufficient' | 'consistent'

export interface DiscrepancyStageView {
  stage: string
  from_stage: string
  expected: number | null
  observed: number | null
  missing: number
  unexplained_missing: number
  duplicate_count: number
  discrepancy_pct: number
  state: DiscrepancyState
  confidence: number
}

export interface DiscrepancyEvidenceView {
  kind: string
  description: string
  metrics: Record<string, unknown>
  timestamp: string
}

export interface DiscrepancyView {
  pipeline_id: string
  source_id: string
  window_start: string
  window_end: string
  state: DiscrepancyState
  stages: DiscrepancyStageView[]
  missing_total: number
  discrepancy_pct: number
  first_discrepancy_stage: string | null
  location_certain: boolean
  evidence: DiscrepancyEvidenceView[]
  priority: string | null
  confidence: number | null
  recovery_status: string
  incident_id: string | null
  incident_state: string | null
  detected_at: string | null
}
