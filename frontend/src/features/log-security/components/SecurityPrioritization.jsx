import { ShieldAlert } from 'lucide-react'
import { assessSecurityIncident } from '../lib/security'

/**
 * Security-informed stage prioritization for a single incident. Derived
 * purely from the incident's frozen evidence fields (stage criticality per
 * blueprint §6) — no new endpoint, no exploitability/reachability domain.
 */
export default function SecurityPrioritization({ detail }) {
  const assessment = assessSecurityIncident(detail)
  const tone =
    assessment.effectivePriority === 'critical'
      ? 'bad'
      : assessment.effectivePriority === 'high'
        ? 'warn'
        : undefined

  return (
    <div className="gs-alert" data-tone={tone}>
      <ShieldAlert size={15} aria-hidden="true" />
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
          <h4 className="gs-kv-label">Security priority</h4>
          <span className="gs-badge" data-tone={tone === 'bad' ? 'critical' : tone === 'warn' ? 'medium' : 'info'}>
            {assessment.effectivePriority}
          </span>
        </div>
        <p style={{ marginTop: 4 }}>{assessment.note}</p>
        {assessment.coreStages.length > 0 && (
          <div className="gs-sublist" style={{ marginTop: 8 }}>
            {assessment.coreStages.map((stage) => (
              <span key={stage} className="gs-chip">
                core: {stage}
              </span>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
