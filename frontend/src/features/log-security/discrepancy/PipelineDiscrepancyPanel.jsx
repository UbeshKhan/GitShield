/**
 * Pipeline discrepancy panel (CP-15).
 *
 * Integration-ready component for the existing Log Security dashboard. It
 * reads `DiscrepancyView[]` from `GET /api/v1/pipeline-discrepancies`
 * (built by `backend/app/logguard/detection/discrepancy/router.py`) and shows:
 * pipeline stages, expected vs observed counts, discrepancy percentage, the
 * first suspected loss stage, evidence and confidence, incident severity and
 * recovery status.
 *
 * It is a standalone file so the shared dashboard page is not modified while
 * CP-14 works on it. Mount it with one import:
 *   <PipelineDiscrepancyPanel views={discrepancies} onRefresh={reload} />
 */
import {
  confidenceLabel,
  firstStageLabel,
  formatCount,
  formatPct,
  formatTime,
  locationLabel,
  priorityLabel,
  recoveryLabel,
  stageLabel,
  stateLabel,
  stateTone,
  transitionLabel,
} from './pipelineDiscrepancy'

function Stat({ label, value }) {
  return (
    <div className="rounded-md border border-slate-200 bg-slate-50 p-2">
      <div className="text-[11px] uppercase tracking-wide text-slate-500">{label}</div>
      <div className="mt-0.5 text-sm font-semibold text-slate-800">{value}</div>
    </div>
  )
}

function StageRow({ row }) {
  return (
    <tr className="border-t border-slate-100">
      <td className="py-1.5 pr-2 text-sm text-slate-700">{transitionLabel(row.from_stage, row.stage)}</td>
      <td className="py-1.5 pr-2 text-right font-mono text-xs text-slate-600">
        {formatCount(row.expected)} → {formatCount(row.observed)}
      </td>
      <td className="py-1.5 pr-2 text-right font-mono text-xs text-slate-600">
        {row.unexplained_missing > 0 ? `−${row.unexplained_missing}` : '0'}
      </td>
      <td className="py-1.5 pr-2 text-right font-mono text-xs text-slate-600">
        {formatPct(row.discrepancy_pct)}
      </td>
      <td className="py-1.5 text-right">
        <span className={`rounded border px-1.5 py-0.5 text-[11px] ${stateTone(row.state)}`}>
          {row.state}
        </span>
      </td>
    </tr>
  )
}

function SourceView({ view }) {
  return (
    <article className="rounded-lg border border-slate-200 bg-white p-3" data-testid="discrepancy-source">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-slate-800">{view.source_id}</h3>
          <p className="text-xs text-slate-500">
            {formatTime(view.window_start)} – {formatTime(view.window_end)}
          </p>
        </div>
        <span className={`rounded-md border px-2 py-1 text-xs font-medium ${stateTone(view.state)}`}>
          {stateLabel(view.state)}
        </span>
      </header>

      <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
        <Stat label="Discrepancy" value={formatPct(view.discrepancy_pct)} />
        <Stat label="Missing events" value={formatCount(view.missing_total)} />
        <Stat label="First stage" value={firstStageLabel(view)} />
        <Stat label="Severity" value={priorityLabel(view.priority)} />
        <Stat label="Confidence" value={confidenceLabel(view.confidence)} />
        <Stat label="Recovery" value={recoveryLabel(view.recovery_status)} />
        <Stat label="Loss location" value={view.location_certain ? 'confirmed' : 'unconfirmed'} />
        <Stat label="Evidence items" value={String(view.evidence.length)} />
      </div>

      <p className="mt-2 text-xs text-slate-500">{locationLabel(view)}</p>

      {view.stages.length > 0 ? (
        // Narrow screens: scroll the 5-column table inside the card instead of
        // widening the whole page.
        <div className="mt-3 overflow-x-auto">
          <table
            className="w-full min-w-[420px]"
            aria-label={`Stage counts for ${view.source_id}`}
          >
            <thead>
              <tr className="text-[11px] uppercase tracking-wide text-slate-500">
                <th className="pb-1 text-left font-medium">Stage transition</th>
                <th className="pb-1 text-right font-medium">Expected → observed</th>
                <th className="pb-1 text-right font-medium">Missing</th>
                <th className="pb-1 text-right font-medium">Discrepancy</th>
                <th className="pb-1 text-right font-medium">State</th>
              </tr>
            </thead>
            <tbody>
              {view.stages.map((row) => (
                <StageRow key={`${row.from_stage}-${row.stage}`} row={row} />
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="mt-3 text-sm text-slate-500">No stage counts reported for this window.</p>
      )}

      {view.evidence.length > 0 && (
        <details className="mt-3">
          <summary className="cursor-pointer text-xs font-medium text-slate-600">
            Evidence ({view.evidence.length})
          </summary>
          <ul className="mt-1 space-y-1">
            {view.evidence.map((item, index) => (
              <li key={`${item.kind}-${index}`} className="rounded border border-slate-100 bg-slate-50 p-2">
                <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                  {item.kind}
                </div>
                <p className="text-xs text-slate-700">{item.description}</p>
              </li>
            ))}
          </ul>
        </details>
      )}
    </article>
  )
}

export default function PipelineDiscrepancyPanel({ views = [], onRefresh, title = 'Pipeline discrepancies' }) {
  return (
    <section
      className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm"
      aria-labelledby="pipeline-discrepancy-title"
    >
      <div className="mb-3 flex items-center justify-between gap-2">
        <h2
          id="pipeline-discrepancy-title"
          className="text-sm font-semibold uppercase tracking-wide text-slate-500"
        >
          {title}
        </h2>
        {onRefresh && (
          <button
            type="button"
            onClick={onRefresh}
            className="rounded border border-slate-300 px-2 py-1 text-xs text-slate-600 hover:bg-slate-50"
          >
            Refresh
          </button>
        )}
      </div>

      {views.length === 0 ? (
        <p className="py-4 text-sm text-slate-500">
          No stage-count windows received yet. Counts are compared only when a source reports them.
        </p>
      ) : (
        <div className="space-y-3">
          {views.map((view) => (
            <SourceView key={`${view.pipeline_id}-${view.source_id}`} view={view} />
          ))}
        </div>
      )}
      <p className="mt-3 text-xs text-slate-400">
        Expected counts come from the upstream stage. Missing events are reported only when the
        available telemetry supports them; {stageLabel('entry')} counts are never estimated.
      </p>
    </section>
  )
}
