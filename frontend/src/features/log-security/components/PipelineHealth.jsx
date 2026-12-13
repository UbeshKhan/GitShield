import { HealthPill } from './Badge'
import Discrepancies from './Discrepancies'
import StageCounts from './StageCounts'
import { Section } from './StateViews'

/** Overall pipeline health: status, last batch time, stage counts, deltas. */
export default function PipelineHealth({ health, detail }) {
  return (
    <Section
      title="Pipeline health"
      actions={
        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 8 }}>
          {health.last_batch_time ? (
            <span className="gs-note">last batch {health.last_batch_time}</span>
          ) : null}
          <HealthPill status={health.status} />
        </div>
      }
    >
      <StageCounts metrics={health.metrics} detail={detail} />
      <div style={{ marginTop: 16 }}>
        <Discrepancies metrics={health.metrics} />
      </div>
    </Section>
  )
}
