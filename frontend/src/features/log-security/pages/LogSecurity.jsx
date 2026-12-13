import { useMemo, useState } from 'react'
import { Activity, KeyRound, ScrollText } from 'lucide-react'
import CollectorsPanel from '../components/CollectorsPanel'
import DashboardSummary from '../components/DashboardSummary'
import IncidentDetail from '../components/IncidentDetail'
import IncidentList from '../components/IncidentList'
import PipelineHealth from '../components/PipelineHealth'
import SimulatorPanel from '../components/SimulatorPanel'
import { Disconnected } from '../components/StateViews'
import MissingSourcesSection from '../components/MissingSourcesSection'
import PipelineDiscrepancyPanel from '../discrepancy/PipelineDiscrepancyPanel'
import {
  getCollectors,
  getDashboardSummary,
  getIncident,
  getIncidents,
  getPipelines,
  getPipelineDiscrepancies,
  getPipelineHealth,
} from '../services/api'
import { useRequest } from '../services/useRequest'
import PageHeader from '../../../components/PageHeader.jsx'

/** Reads the write-key for POST /incidents/{id}/explain (kept in localStorage,
 *  never committed to the repo). The dashboard's own content is read-only. */
function useApiKey() {
  const [key, setKey] = useState(() => localStorage.getItem('logguard.apiKey') ?? '')
  const update = (value) => {
    setKey(value)
    if (value) localStorage.setItem('logguard.apiKey', value)
    else localStorage.removeItem('logguard.apiKey')
  }
  return [key, update]
}

/**
 * Log Security (LogGuard).
 *
 * Pipeline health, stage-count discrepancies, missing-source incidents,
 * root-cause analysis, security prioritization, collectors and the simulator.
 * All data comes from the frozen `/api/v1` LogGuard contracts; this page only
 * changed its visual presentation.
 */
export default function LogSecurityPage() {
  const [apiKey, setApiKey] = useApiKey()
  const [selectedId, setSelectedId] = useState(null)

  const summary = useRequest(getDashboardSummary, [])
  const pipelines = useRequest(getPipelines, [])
  const incidents = useRequest(getIncidents, [])
  const collectors = useRequest(getCollectors, [])
  const discrepancies = useRequest(getPipelineDiscrepancies, [])

  const pipelineId = pipelines.data?.[0]?.id
  const health = useRequest(
    () =>
      pipelineId
        ? getPipelineHealth(pipelineId)
        : Promise.resolve({
            pipeline_id: '',
            status: 'unknown',
            last_batch_time: null,
            metrics: {},
          }),
    [pipelineId],
  )
  const detail = useRequest(
    () => (selectedId ? getIncident(selectedId) : Promise.resolve(null)),
    [selectedId],
  )

  // Any primary read being "disconnected" means the backend is unreachable.
  const disconnected = useMemo(
    () => [summary, health, incidents].some((state) => state.disconnected),
    [summary, health, incidents],
  )
  const anyError =
    summary.error || health.error || incidents.error || collectors.error || discrepancies.error

  // After a simulator run, refresh the read sections so the new batch and any
  // incidents it produced appear without a manual reload.
  const refreshAll = () => {
    summary.refetch()
    health.refetch()
    incidents.refetch()
    collectors.refetch()
    discrepancies.refetch()
  }

  return (
    <>
      <PageHeader
        eyebrow="LogGuard · Log observability"
        title="Know when the logs stop arriving."
        description="Pipeline health, stage-count discrepancies, missing sources and incidents with root-cause evidence. Every value is read from the LogGuard API."
      />

      {disconnected && (
        <Disconnected
          onRetry={() => {
            summary.refetch()
            health.refetch()
            incidents.refetch()
            collectors.refetch()
          }}
        />
      )}

      <div className="gs-grid gs-grid--main">
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          {/* Overview */}
          {summary.loading ? (
            <p className="gs-note">Loading overview…</p>
          ) : summary.error ? (
            <div>
              <Disconnected onRetry={summary.refetch} />
              <p className="gs-note" style={{ color: 'var(--gs-danger)', marginTop: 4 }}>
                {summary.error}
              </p>
            </div>
          ) : summary.data ? (
            <DashboardSummary summary={summary.data} />
          ) : null}

          {/* Pipeline health + counts + discrepancies */}
          {health.loading ? (
            <p className="gs-note">Loading pipeline health…</p>
          ) : health.error ? (
            <div>
              <Disconnected onRetry={health.refetch} />
              <p className="gs-note" style={{ color: 'var(--gs-danger)', marginTop: 4 }}>
                {health.error}
              </p>
            </div>
          ) : health.data ? (
            <PipelineHealth health={health.data} detail={detail.data} />
          ) : null}

          {/* CP-15 pipeline discrepancies (latest window per source) */}
          {discrepancies.loading ? (
            <p className="gs-note">Loading pipeline discrepancies…</p>
          ) : discrepancies.error ? (
            <div>
              <Disconnected onRetry={discrepancies.refetch} />
              <p className="gs-note" style={{ color: 'var(--gs-danger)', marginTop: 4 }}>
                {discrepancies.error}
              </p>
            </div>
          ) : (
            <PipelineDiscrepancyPanel
              views={discrepancies.data ?? []}
              onRefresh={discrepancies.refetch}
            />
          )}

          {/* Incidents */}
          {incidents.loading ? (
            <p className="gs-note">Loading incidents…</p>
          ) : incidents.error ? (
            <div>
              <Disconnected onRetry={incidents.refetch} />
              <p className="gs-note" style={{ color: 'var(--gs-danger)', marginTop: 4 }}>
                {incidents.error}
              </p>
            </div>
          ) : incidents.data ? (
            <>
              <MissingSourcesSection
                incidents={incidents.data}
                selectedId={selectedId}
                onSelect={setSelectedId}
              />
              <IncidentList
                incidents={incidents.data}
                selectedId={selectedId}
                onSelect={setSelectedId}
              />
              {selectedId && detail.data && <IncidentDetail detail={detail.data} apiKey={apiKey} />}
            </>
          ) : null}
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <section className="gs-card">
            <header className="gs-card-head">
              <h2 className="gs-card-title">
                <KeyRound size={12} aria-hidden="true" /> Write access
              </h2>
            </header>
            <div className="gs-card-body">
              <label className="gs-field" style={{ gap: 6 }}>
                <span className="gs-label">Write API key</span>
                <input
                  type="password"
                  value={apiKey}
                  onChange={(event) => setApiKey(event.target.value)}
                  placeholder="UUIDv4 (optional)"
                  className="gs-input"
                  aria-label="Write API key"
                  autoComplete="off"
                />
              </label>
              <p className="gs-note">
                Needed only for explain and simulate. The key stays in this browser.
              </p>
            </div>
          </section>

          <SimulatorPanel apiKey={apiKey} onRun={refreshAll} />
          {collectors.data && <CollectorsPanel collectors={collectors.data} />}

          <section className="gs-card">
            <header className="gs-card-head">
              <h2 className="gs-card-title">
                <Activity size={14} aria-hidden="true" /> About this page
              </h2>
            </header>
            <div className="gs-card-body">
              <p className="gs-note">
                LogGuard compares what each pipeline stage should have produced with what arrived.
                A gap becomes an incident with evidence and a root-cause explanation.
              </p>
              <p className="gs-note" style={{ marginTop: 8 }}>
                Reads use your signed-in Supabase session, so you only see your own and system
                incidents. Write actions (explain, simulate) also need the write key above.
              </p>
              <p className="gs-note" style={{ marginTop: 8, display: 'flex', alignItems: 'center', gap: 6 }}>
                <ScrollText size={12} aria-hidden="true" /> Source: /api/v1 LogGuard contracts.
              </p>
            </div>
          </section>
        </div>
      </div>

      {anyError && !disconnected && (
        <p className="gs-note" style={{ color: 'var(--gs-danger)' }}>
          Some sections failed to load: {anyError}
        </p>
      )}
    </>
  )
}
