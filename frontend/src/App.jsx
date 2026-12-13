import { Routes, Route, Navigate } from 'react-router-dom'
import Layout from './components/Layout.jsx'
import RequireAuth from './auth/RequireAuth.jsx'
import Login from './pages/Login.jsx'
import Signup from './pages/Signup.jsx'
import Dashboard from './pages/Dashboard.jsx'
import RepositoryAnalysis from './pages/RepositoryAnalysis.jsx'
import AnalysisProgress from './pages/AnalysisProgress.jsx'
import Findings from './pages/Findings.jsx'
import Reports from './pages/Reports.jsx'
import Settings from './pages/Settings.jsx'
import Connections from './pages/Connections.jsx'
import NotFound from './pages/NotFound.jsx'
import LogSecurity from './features/log-security/pages/LogSecurity.jsx'
import MarketingLayout from './marketing/layouts/MarketingLayout.jsx'
import Home from './marketing/pages/Home.jsx'

export default function App() {
  return (
    <Routes>
      {/* Public authentication pages: no dashboard shell. */}
      <Route path="/login" element={<Login />} />
      <Route path="/signup" element={<Signup />} />

      {/* Public marketing site: no dashboard sidebar or header. */}
      <Route element={<MarketingLayout />}>
        <Route index element={<Home />} />
        <Route path="*" element={<NotFound />} />
      </Route>

      {/* Application shell: requires a valid backend session. */}
      <Route element={<RequireAuth />}>
        <Route element={<Layout />}>
          <Route path="dashboard" element={<Dashboard />} />
          <Route path="analysis/new" element={<RepositoryAnalysis />} />
          <Route path="analysis/:analysisId" element={<AnalysisProgress />} />
          <Route path="findings" element={<Findings />} />
          <Route path="reports" element={<Reports />} />
          <Route path="log-security" element={<LogSecurity />} />
          <Route path="settings" element={<Settings />} />
          <Route path="connections" element={<Connections />} />
        </Route>
      </Route>

      {/* The dashboard used to live at "/"; keep old links working. */}
      <Route path="/home" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
