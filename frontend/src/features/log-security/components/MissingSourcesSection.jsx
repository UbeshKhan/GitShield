import { Section, Empty } from './StateViews'
import { SeverityBadge, StatusBadge } from './Badge'

/** Displays missing sources, silence duration, expected activity, and recovery status. */
export default function MissingSourcesSection({ incidents, onSelect, selectedId }) {
  // Filter incidents that have source_silence, volume_drop, intermittent_delivery or source_recovery
  const disappearanceIncidents = incidents.filter((incident) => {
    return (
      incident.summary &&
      (incident.summary.includes('silent') ||
        incident.summary.includes('volume drop') ||
        incident.summary.includes('Intermittent') ||
        incident.summary.includes('resumed'))
    )
  })

  return (
    <Section title={`Missing Sources & Disappearance Alerts (${disappearanceIncidents.length})`}>
      {disappearanceIncidents.length === 0 ? (
        <Empty message="All log sources are active and delivering expected volume." />
      ) : (
        <ul style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
          {disappearanceIncidents.map((incident) => {
            const selected = incident.id === selectedId
            return (
              <li key={incident.id}>
                <button
                  type="button"
                  aria-label={incident.summary}
                  onClick={() => onSelect(incident.id)}
                  aria-pressed={selected}
                  className="gs-finding-summary"
                  style={{
                    gridTemplateColumns: 'minmax(0, 1fr) auto',
                    borderRadius: 10,
                    border: selected ? '1px solid rgba(52,211,153,0.3)' : '1px solid transparent',
                    background: selected ? 'rgba(52,211,153,0.06)' : 'transparent',
                  }}
                >
                  <span className="gs-finding-main">
                    <span className="gs-finding-title">{incident.summary}</span>
                    <span className="gs-finding-meta">detected {incident.detected_at}</span>
                  </span>
                  <span style={{ display: 'flex', gap: 6, flex: 'none' }}>
                    <StatusBadge status={incident.status} />
                    <SeverityBadge priority={incident.priority} />
                  </span>
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </Section>
  )
}
