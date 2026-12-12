/**
 * Presentation helpers for pipeline discrepancies (CP-15).
 *
 * Pure functions only: they never infer counts or a loss location. Text that
 * the backend has not confirmed stays "unconfirmed" here as well.
 */
import type { DiscrepancyState, DiscrepancyView } from './discrepancyTypes'

const STATE_LABELS: Record<DiscrepancyState, string> = {
  confirmed: 'Confirmed discrepancy',
  suspected: 'Suspected discrepancy',
  insufficient: 'Insufficient telemetry',
  consistent: 'Counts consistent',
}

const STATE_TONES: Record<DiscrepancyState, string> = {
  confirmed: 'border-red-300 bg-red-50 text-red-800',
  suspected: 'border-amber-300 bg-amber-50 text-amber-800',
  insufficient: 'border-slate-300 bg-slate-50 text-slate-600',
  consistent: 'border-emerald-300 bg-emerald-50 text-emerald-800',
}

export function stateLabel(state: string): string {
  return STATE_LABELS[state as DiscrepancyState] ?? state
}

export function stateTone(state: string): string {
  return STATE_TONES[state as DiscrepancyState] ?? STATE_TONES.insufficient
}

export function formatPct(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '—'
  return `${(value * 100).toFixed(1)}%`
}

export function formatCount(value: number | null | undefined): string {
  return value == null ? '—' : String(value)
}

export function formatTime(iso: string): string {
  const value = new Date(iso)
  return Number.isNaN(value.getTime()) ? '—' : value.toLocaleString()
}

export function stageLabel(stage: string): string {
  return stage === 'entry' ? 'source' : stage
}

export function transitionLabel(from: string, to: string): string {
  return `${stageLabel(from)} → ${stageLabel(to)}`
}

export function firstStageLabel(view: DiscrepancyView): string {
  if (view.first_discrepancy_stage) return view.first_discrepancy_stage
  if (view.state === 'insufficient') return 'not measurable'
  return 'none'
}

export function locationLabel(view: DiscrepancyView): string {
  if (!view.first_discrepancy_stage) return 'No loss location claimed'
  return view.location_certain
    ? `First divergence at ${view.first_discrepancy_stage}`
    : `Earliest visible divergence at ${view.first_discrepancy_stage} (location unconfirmed)`
}

export function recoveryLabel(status: string): string {
  switch (status) {
    case 'recovered':
      return 'Recovered'
    case 'recovering':
      return 'Recovering'
    case 'unverified':
      return 'Recovery unverified (telemetry missing)'
    default:
      return 'Not recovered'
  }
}

export function confidenceLabel(confidence: number | null | undefined): string {
  if (confidence == null) return 'confidence unknown'
  if (confidence >= 0.75) return 'high confidence'
  if (confidence >= 0.5) return 'medium confidence'
  return 'low confidence'
}

export function priorityLabel(priority: string | null | undefined): string {
  if (!priority) return 'no incident'
  return priority.charAt(0).toUpperCase() + priority.slice(1)
}

/** Worst state across a list of views; used for a compact page badge. */
export function worstState(views: DiscrepancyView[]): DiscrepancyState {
  const order: DiscrepancyState[] = ['consistent', 'insufficient', 'suspected', 'confirmed']
  let worst: DiscrepancyState = 'consistent'
  for (const view of views) {
    if (order.indexOf(view.state) > order.indexOf(worst)) worst = view.state
  }
  return worst
}
