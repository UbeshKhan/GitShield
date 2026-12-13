import { Empty, Section } from './StateViews'

/** Registered Vector / synthetic collectors (matrix A9: api_endpoint optional). */
export default function CollectorsPanel({ collectors }) {
  return (
    <Section title="Collectors">
      {collectors.length === 0 ? (
        <Empty message="No collectors registered." />
      ) : (
        <ul style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          {collectors.map((collector) => (
            <li key={collector.id} className="gs-card" style={{ padding: '9px 11px' }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                <span style={{ color: 'var(--gs-text)', fontSize: '0.82rem', fontWeight: 500 }}>
                  {collector.name}
                </span>
                <span className="gs-badge" data-tone="info">
                  {collector.type}
                </span>
              </div>
              <div className="gs-note" style={{ marginTop: 4 }}>
                {collector.host}:<span className="gs-mono">{collector.metrics_endpoint}</span>
              </div>
              {collector.last_seen && (
                <div className="gs-note" style={{ fontSize: 10.5, marginTop: 2 }}>
                  last seen {collector.last_seen}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </Section>
  )
}
