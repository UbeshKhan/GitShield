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
        <div className="flex items-center gap-2">
          {health.last_batch_time ? (
            <span className="text-xs text-slate-400">last batch {health.last_batch_time}</span>
          ) : null}
          <HealthPill status={health.status} />
        </div>
      }
    >
      <StageCounts metrics={health.metrics} detail={detail} />
      <div className="mt-4">
        <Discrepancies metrics={health.metrics} />
      </div>
    </Section>
  )
}
