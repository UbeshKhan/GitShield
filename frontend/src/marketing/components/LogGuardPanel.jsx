import { Check } from 'lucide-react'
import { logguard } from '../content/site.js'

/**
 * LogGuard: copy on the left, a live-looking pipeline panel on the right.
 *
 * The panel is illustrative: counts are dashes on purpose, because the
 * marketing page does not show real operational data.
 */
export default function LogGuardPanel() {
  return (
    <section className="mkt-section" id="logguard" aria-labelledby="mkt-logguard-title">
      <div className="mkt-section-head">
        <span className="mkt-eyebrow">{logguard.eyebrow}</span>
        <h2 id="mkt-logguard-title" className="mkt-h2">
          {logguard.title}
        </h2>
        <p className="mkt-lead">{logguard.lead}</p>
      </div>

      <div className="mkt-split">
        <div className="mkt-panel mkt-reveal">
          <div className="mkt-panel-head">
            <span className="mkt-panel-title">Findings · pipeline</span>
            <span className="mkt-live">
              <i aria-hidden="true" /> Live view
            </span>
          </div>

          <div className="mkt-log">
            <div className="mkt-log-row mkt-log-row--head">
              <span>Time</span>
              <span>State</span>
              <span>Event</span>
              <span>Stage</span>
            </div>
            {logguard.rows.map((row) => (
              <div className="mkt-log-row" key={row.title}>
                <span className="mkt-log-time">--:--:--</span>
                <span className="mkt-sev" data-sev={row.sev.toLowerCase()}>
                  {row.sev}
                </span>
                <span className="mkt-log-title">{row.title}</span>
                <span className="mkt-log-meta">{row.meta}</span>
              </div>
            ))}
          </div>

          <p className="mkt-panel-note">{logguard.disclosure}</p>
        </div>

        <div className="mkt-panel mkt-reveal" style={{ '--delay': '90ms' }}>
          <div className="mkt-panel-head">
            <span className="mkt-panel-title">Pipeline map</span>
            <span className="mkt-chip">Expected / observed</span>
          </div>

          <ol className="mkt-stages">
            {logguard.stages.map((stage) => (
              <li className="mkt-stage" key={stage.name} data-state={stage.state}>
                <span className="mkt-stage-dot" aria-hidden="true" />
                <span className="mkt-stage-name">{stage.name}</span>
                <span className="mkt-stage-count">— / —</span>
                <span className="mkt-stage-state">
                  {stage.state === 'ok' ? 'ok' : stage.state === 'gap' ? 'gap' : 'missing'}
                </span>
              </li>
            ))}
          </ol>

          <ul className="mkt-bullets">
            {logguard.bullets.map((bullet) => (
              <li key={bullet}>
                <Check size={13} strokeWidth={3} aria-hidden="true" />
                <span>{bullet}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </section>
  )
}
