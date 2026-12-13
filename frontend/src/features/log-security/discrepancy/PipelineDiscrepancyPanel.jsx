/**
 * Pipeline discrepancy panel (CP-15).
 *
 * Reads `DiscrepancyView[]` from `GET /api/v1/pipeline-discrepancies` (built by
 * `backend/app/logguard/detection/discrepancy/router.py`) and shows pipeline
 * stages, expected vs observed counts, discrepancy percentage, the first
 * suspected loss stage, evidence and confidence, incident severity and
 * recovery status.
 *
 * Visual presentation only was changed for the GitShield redesign; the props,
 * labels and data mapping are unchanged.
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
  transitionLabel,
} from './pipelineDiscrepancy'

const TONE_TO_GS = {
  critical: 'critical',
  high: 'high',
  medium: 'medium',
  low: 'low',
}

function toneFor(row) {
  return TONE_TO_GS[row.priority] || 'info'
}

function Stat({ label, value }) {
  return (
    <div className="gs-kv">
      <span className="gs-kv-label">{label}</span>
      <span className="gs-kv-value">{value}</span>
    </div>
  )
}

function StageRow({ row }) {
  return (
    <tr>
      <td>{transitionLabel(row.from_stage, row.stage)}</td>
      <td className="gs-cell-num gs-mono">
        {formatCount(row.expected)} → {formatCount(row.observed)}
      </td>
      <td className="gs-cell-num gs-mono">
        {row.unexplained_missing > 0 ? `−${row.unexplained_missing}` : '0'}
      </td>
      <td className="gs-cell-num gs-mono">{formatPct(row.discrepancy_pct)}</td>
      <td className="gs-cell-num">
        <span className="gs-badge" data-tone={toneFor(row)}>
          {row.state}
        </span>
      </td>
    </tr>
  )
}

function SourceView({ view }) {
  return (
    <article
      className="gs-card gs-card--pad"
      data-testid="discrepancy-source"
      style={{ padding: 14 }}
    >
      <header
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 8,
        }}
      >
        <div>
          <h3 className="gs-h2">{view.source_id}</h3>
          <p className="gs-note">
            {formatTime(view.window_start)} – {formatTime(view.window_end)}
          </p>
        </div>
        <span className="gs-badge" data-tone={toneFor(view)}>
          {stateLabel(view.state)}
        </span>
      </header>

      <div className="gs-grid gs-grid--4" style={{ gap: 10, marginTop: 12 }}>
        <Stat label="Discrepancy" value={formatPct(view.discrepancy_pct)} />
        <Stat label="Missing events" value={formatCount(view.missing_total)} />
        <Stat label="First stage" value={firstStageLabel(view)} />
        <Stat label="Severity" value={priorityLabel(view.priority)} />
        <Stat label="Confidence" value={confidenceLabel(view.confidence)} />
        <Stat label="Recovery" value={recoveryLabel(view.recovery_status)} />
        <Stat label="Loss location" value={view.location_certain ? 'confirmed' : 'unconfirmed'} />
        <Stat label="Evidence items" value={String(view.evidence.length)} />
      </div>

      <p className="gs-note" style={{ marginTop: 10 }}>
        {locationLabel(view)}
      </p>

      {view.stages.length > 0 ? (
        // Narrow screens: scroll the 5-column table inside the card instead of
        // widening the whole page.
        <div className="gs-table-scroll" style={{ marginTop: 12 }}>
          <table className="gs-table" style={{ minWidth: 420 }} aria-label={`Stage counts for ${view.source_id}`}>
            <thead>
              <tr>
                <th>Stage transition</th>
                <th style={{ textAlign: 'right' }}>Expected → observed</th>
                <th style={{ textAlign: 'right' }}>Missing</th>
                <th style={{ textAlign: 'right' }}>Discrepancy</th>
                <th style={{ textAlign: 'right' }}>State</th>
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
        <p className="gs-note" style={{ marginTop: 12 }}>
          No stage counts reported for this window.
        </p>
      )}

      {view.evidence.length > 0 && (
        <details style={{ marginTop: 12 }}>
          <summary className="gs-card-link" style={{ cursor: 'pointer' }}>
            Evidence ({view.evidence.length})
          </summary>
          <ul style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 6 }}>
            {view.evidence.map((item, index) => (
              <li key={`${item.kind}-${index}`} className="gs-card" style={{ padding: '8px 10px' }}>
                <div className="gs-kv-label">{item.kind}</div>
                <p className="gs-note">{item.description}</p>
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
    <section className="gs-card" aria-labelledby="pipeline-discrepancy-title">
      <header className="gs-card-head">
        <h2 className="gs-card-title" id="pipeline-discrepancy-title">
          {title}
        </h2>
        {onRefresh && (
          <button type="button" onClick={onRefresh} className="gs-btn gs-btn--ghost gs-btn--sm">
            Refresh
          </button>
        )}
      </header>

      <div className="gs-card-body">
        {views.length === 0 ? (
          <p className="gs-note">
            No stage-count windows received yet. Counts are compared only when a source reports them.
          </p>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            {views.map((view) => (
              <SourceView key={`${view.pipeline_id}-${view.source_id}`} view={view} />
            ))}
          </div>
        )}
        <p className="gs-note" style={{ fontSize: 10.5 }}>
          Expected counts come from the upstream stage. Missing events are reported only when the
          available telemetry supports them; {stageLabel('entry')} counts are never estimated.
        </p>
      </div>
    </section>
  )
}
