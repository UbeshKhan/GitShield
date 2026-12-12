import { useMemo, useState } from 'react'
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

/** Reads the write-key for POST /incidents/{id}/explain (kept in localStorage,
 *  never committed to the repo). */
function useApiKey() {
  const [key, setKey] = useState(() => localStorage.getItem('logguard.apiKey') ?? '')
  const update = (v) => {
    setKey(v)
    if (v) localStorage.setItem('logguard.apiKey', v)
    else localStorage.removeItem('logguard.apiKey')
  }
  return [key, update]
}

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
    () => [summary, health, incidents].some((s) => s.disconnected),
    [summary, health, incidents],
  )
  const anyError =
    summary.error ||
    health.error ||
    incidents.error ||
    collectors.error ||
    discrepancies.error

  // After a simulator run, refresh the read sections so the new batch and
  // any incidents it produced appear without a manual reload.
  const refreshAll = () => {
    summary.refetch()
    health.refetch()
    incidents.refetch()
    collectors.refetch()
    discrepancies.refetch()
  }

  return (
    <div className="mx-auto max-w-6xl p-4 sm:p-6">
      <header className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900">
            Log Security <span className="font-normal text-slate-500">(LogGuard)</span>
          </h1>
          <p className="text-xs text-slate-500">
            Log disappearance &amp; pipeline discrepancy monitoring
          </p>
        </div>
        <label className="flex items-center gap-2 text-xs text-slate-500">
          Write API key
          <input
            type="password"
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
            placeholder="UUIDv4 (optional)"
            className="w-52 rounded border border-slate-300 px-2 py-1 text-xs focus:border-slate-500 focus:outline-none"
          />
        </label>
      </header>

      {disconnected && (
        <div className="mb-4">
          <Disconnected
            onRetry={() => {
              summary.refetch()
              health.refetch()
              incidents.refetch()
              collectors.refetch()
            }}
          />
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          {/* Overview */}
          {summary.loading ? (
            <p className="text-sm text-slate-500">Loading overview…</p>
          ) : summary.error ? (
            <div>
              <Disconnected onRetry={summary.refetch} />
              <p className="mt-1 text-xs text-red-600">{summary.error}</p>
            </div>
          ) : summary.data ? (
            <DashboardSummary summary={summary.data} />
          ) : null}

          {/* Pipeline health + counts + discrepancies */}
          {health.loading ? (
            <p className="text-sm text-slate-500">Loading pipeline health…</p>
          ) : health.error ? (
            <div>
              <Disconnected onRetry={health.refetch} />
              <p className="mt-1 text-xs text-red-600">{health.error}</p>
            </div>
          ) : health.data ? (
            <PipelineHealth health={health.data} detail={detail.data} />
          ) : null}

          {/* CP-15 pipeline discrepancies (latest window per source) */}
          {discrepancies.loading ? (
            <p className="text-sm text-slate-500">Loading pipeline discrepancies…</p>
          ) : discrepancies.error ? (
            <div>
              <Disconnected onRetry={discrepancies.refetch} />
              <p className="mt-1 text-xs text-red-600">{discrepancies.error}</p>
            </div>
          ) : (
            <PipelineDiscrepancyPanel
              views={discrepancies.data ?? []}
              onRefresh={discrepancies.refetch}
            />
          )}

          {/* Incidents */}
          {incidents.loading ? (
            <p className="text-sm text-slate-500">Loading incidents…</p>
          ) : incidents.error ? (
            <div>
              <Disconnected onRetry={incidents.refetch} />
              <p className="mt-1 text-xs text-red-600">{incidents.error}</p>
            </div>
          ) : incidents.data ? (
            <>
              <MissingSourcesSection incidents={incidents.data} selectedId={selectedId} onSelect={setSelectedId} />
              <IncidentList incidents={incidents.data} selectedId={selectedId} onSelect={setSelectedId} />
              {selectedId && detail.data && (
                <IncidentDetail detail={detail.data} apiKey={apiKey} />
              )}
            </>
          ) : null}
        </div>

        <div className="space-y-4">
          <SimulatorPanel apiKey={apiKey} onRun={refreshAll} />
          {collectors.data && <CollectorsPanel collectors={collectors.data} />}
        </div>
      </div>

      {anyError && !disconnected && (
        <p className="mt-4 text-xs text-red-600">Some sections failed to load: {anyError}</p>
      )}
    </div>
  )
}
