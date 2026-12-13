import type { Evidence, IncidentDetail } from '../types'

/**
 * Security-informed view over a *frozen* incident (display-only).
 *
 * This derives stage-criticality risk from the evidence the backend already
 * returns — `evidence[].type` and `metrics.{stage, detected_stages, loss_pct}`.
 * It mirrors blueprint §6 ("LogGuard prioritizes by pipeline stage
 * criticality": unexplained permanent loss at core storage/transmission
 * stages is the highest-impact case) and the CP-4 `assess_security_risk`
 * logic, WITHOUT adding any new endpoint or response field, and WITHOUT the
 * GitShield exploitability/reachability domain (blueprint §6 "Do not merge").
 */

/** Core stages whose permanent loss is highest-impact (blueprint §6). */
export const CORE_STAGES = new Set(['storage', 'transmitter'])

/** Evidence types that represent unexplained permanent loss (matrix §2.4). */
const LOSS_TYPES = new Set([
  'collection_loss',
  'transmission_loss',
  'processing_loss',
  'multi_stage_loss',
])

/** Standard pipeline stage order used to render the counts / deltas. */
export const PIPELINE_ORDER = ['collector', 'transmitter', 'processor', 'storage'] as const

export interface SecurityAssessment {
  /** Core stages implicated by loss-type evidence. */
  coreStages: string[]
  /** Whether the incident's base priority is already high/critical. */
  baseIsHighOrCritical: boolean
  /** Effective priority after the stage-criticality rule. */
  effectivePriority: string
  /** Human-readable rationale surfaced in the UI. */
  note: string
}

function evidenceStages(ev: Evidence): string[] {
  const metrics = (ev.metrics ?? {}) as Record<string, unknown>
  const out: string[] = []
  const detected = metrics['detected_stages']
  if (Array.isArray(detected)) out.push(...detected.map((s) => String(s)))
  if (typeof metrics['stage'] === 'string') out.push(metrics['stage'] as string)
  return out
}

/** Compute the security-informed priority for an incident detail. */
export function assessSecurityIncident(detail: IncidentDetail): SecurityAssessment {
  const lossStages = new Set<string>()
  for (const ev of detail.evidence) {
    if (LOSS_TYPES.has(ev.type)) {
      for (const s of evidenceStages(ev)) lossStages.add(s)
    }
  }
  const coreStages = [...lossStages].filter((s) => CORE_STAGES.has(s)).sort()

  const baseHigh = detail.priority === 'high' || detail.priority === 'critical'

  if (coreStages.length === 0) {
    return {
      coreStages: [],
      baseIsHighOrCritical: baseHigh,
      effectivePriority: detail.priority,
      note: 'No permanent loss at a core storage/transmission stage; detection priority retained.',
    }
  }

  if (baseHigh) {
    return {
      coreStages,
      baseIsHighOrCritical: true,
      effectivePriority: 'critical',
      note:
        `Unexplained permanent loss at core stage(s) ${coreStages.join(', ')} — ` +
        `escalated to critical (base ${detail.priority}).`,
    }
  }

  return {
    coreStages,
    baseIsHighOrCritical: false,
    effectivePriority: detail.priority,
    note:
      `Loss at core stage(s) ${coreStages.join(', ')} is below the escalation bar; ` +
      `base priority ${detail.priority} retained and flagged for review.`,
  }
}

export interface StageDelta {
  from: string
  to: string
  expected: number
  actual: number
  missing: number
  /** True when the drop is a plausible discrepancy (mirrors detection intent). */
  suspicious: boolean
}

/**
 * Compute consecutive-stage deltas from a `/health` `metrics` map
 * (`<stage>_events`). This is a *display* heuristic that flags likely
 * discrepancies; the authoritative incidents come from the detection engine
 * (`GET /incidents`), shown separately in the dashboard.
 */
export function computeStageDeltas(
  metrics: Record<string, number>,
  stages: readonly string[] = PIPELINE_ORDER,
): StageDelta[] {
  const deltas: StageDelta[] = []
  for (let i = 1; i < stages.length; i++) {
    const from = stages[i - 1]
    const to = stages[i]
    const expected = metrics[`${from}_events`] ?? 0
    const actual = metrics[`${to}_events`] ?? 0
    const missing = expected - actual
    // Percentage path when volume is meaningful, absolute otherwise.
    const suspicious =
      expected >= 100
        ? missing > expected * 0.05
        : missing > 5
    deltas.push({ from, to, expected, actual, missing, suspicious })
  }
  return deltas
}

/**
 * "Generated" is the expected count entering the pipeline. The frozen
 * `/health` DTO exposes only `<stage>_events` (collected/transmitted/
 * processed/stored) — it does NOT expose `generated`. So the dashboard shows
 * it only when a populated loss incident provides `metrics.expected`;
 * otherwise it is reported as unavailable (documented gap, not invented).
 */
export function deriveGeneratedCount(detail: IncidentDetail | null): number | null {
  if (!detail) return null
  for (const ev of detail.evidence) {
    const expected = (ev.metrics ?? {})['expected']
    if (typeof expected === 'number') return expected
  }
  return null
}
