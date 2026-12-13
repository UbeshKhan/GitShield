import { Outlet, Navigate, useLocation } from 'react-router-dom'
import { Loader2 } from 'lucide-react'
import { useAuth } from './AuthContext.jsx'

/**
 * Route guard for the application shell.
 *
 * - While the session check runs, show a small status line.
 * - Without a valid session, go to /login.
 */
export default function RequireAuth() {
  const { status, authenticated, error, refresh } = useAuth()
  const location = useLocation()

  if (status === 'checking') {
    return (
      <div className="gs-app gs-auth-splash" role="status" aria-live="polite">
        <Loader2 size={18} className="gs-spin" aria-hidden="true" />
        Checking your session…
      </div>
    )
  }

  if (status === 'error') {
    return (
      <div className="gs-app gs-auth-splash" role="alert">
        <p>{error}</p>
        <button type="button" className="gs-btn gs-btn--ghost gs-btn--sm" onClick={refresh}>
          Retry
        </button>
      </div>
    )
  }

  if (!authenticated) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />
  }

  return <Outlet />
}
