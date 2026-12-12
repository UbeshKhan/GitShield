import { Routes, Route, Navigate } from 'react-router-dom'
import Layout from './components/Layout.jsx'
import Dashboard from './pages/Dashboard.jsx'
import RepositoryAnalysis from './pages/RepositoryAnalysis.jsx'
import AnalysisProgress from './pages/AnalysisProgress.jsx'
import Findings from './pages/Findings.jsx'
import Reports from './pages/Reports.jsx'
import Settings from './pages/Settings.jsx'
import LogSecurity from './features/log-security/pages/LogSecurity.jsx'

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Dashboard />} />
        <Route path="analysis/new" element={<RepositoryAnalysis />} />
        <Route path="analysis/:analysisId" element={<AnalysisProgress />} />
        <Route path="findings" element={<Findings />} />
        <Route path="reports" element={<Reports />} />
        <Route path="log-security" element={<LogSecurity />} />
        <Route path="settings" element={<Settings />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  )
}
