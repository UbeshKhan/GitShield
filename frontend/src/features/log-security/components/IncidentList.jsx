import { SeverityBadge, StatusBadge } from './Badge'
import { Empty, Section } from './StateViews'

/** Missing-log / disappearance incidents with severity, status, timestamp. */
export default function IncidentList({ incidents, selectedId, onSelect }) {
  return (
    <Section title={`Incidents (${incidents.length})`}>
      {incidents.length === 0 ? (
        <Empty message="No incidents detected. Pipeline is clean or no data ingested." />
      ) : (
        <ul style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
          {incidents.map((incident) => {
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
