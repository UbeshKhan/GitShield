import { Section, Empty } from './StateViews'

function Stat({ label, value, tone }) {
  return (
    <div className="gs-stat" style={{ padding: 14 }}>
      <span className="gs-stat-label">{label}</span>
      <span className="gs-stat-value" data-tone={tone} style={{ fontSize: '1.5rem' }}>
        {value}
      </span>
    </div>
  )
}

export default function Summary({ summary }) {
  return (
    <Section
      title="Overview"
      actions={<span className="gs-note">updated {summary.last_update}</span>}
    >
      <div className="gs-grid gs-grid--3" style={{ gap: 10 }}>
        <Stat label="Total incidents" value={summary.total_incidents} />
        <Stat label="Open incidents" value={summary.open_incidents} tone="warn" />
        <Stat
          label="High / critical"
          value={summary.high_priority}
          tone={summary.high_priority > 0 ? 'bad' : 'good'}
        />
      </div>
      {summary.total_incidents === 0 ? (
        <Empty message="No incidents recorded yet. Ingest a batch to run detection." />
      ) : null}
    </Section>
  )
}
