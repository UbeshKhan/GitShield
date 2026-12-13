import { useCallback, useEffect, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { ChevronRight, Menu, LogOut, LogIn, RefreshCw } from 'lucide-react'
import { api } from '../services/api.js'
import { useAuth } from '../auth/AuthContext.jsx'
import { routeMetaFor } from '../lib/navigation.js'
import BrandLogo from './BrandLogo.jsx'

/**
 * Compact application header: breadcrumb, page name and the live backend
 * status. The status comes from GET /health (with GET /meta for the provider
 * name) and is re-checked every 30s. Nothing here is decorative or invented.
 */
export default function Header({ onOpenNav }) {
  const location = useLocation()
  const meta = routeMetaFor(location.pathname)
  const [status, setStatus] = useState('checking') // checking | online | degraded | offline
  const [detail, setDetail] = useState(null)
  const navigate = useNavigate()
  const { authenticated, user, signOut } = useAuth()

  const check = useCallback(async () => {
    try {
      const health = await api.health()
      const info = await api.meta().catch(() => null)
      setStatus(health?.status === 'ok' ? 'online' : 'degraded')
      setDetail(info)
    } catch {
      setStatus('offline')
    }
  }, [])

  useEffect(() => {
    let alive = true
    check().catch(() => alive && setStatus('offline'))
    const id = setInterval(() => {
      if (alive) check()
    }, 30000)
    return () => {
      alive = false
      clearInterval(id)
    }
  }, [check])

  const handleLogout = useCallback(async () => {
    await signOut()
    navigate('/login', { replace: true })
  }, [signOut, navigate])

  const tone = status === 'online' ? 'good' : status === 'checking' ? 'info' : 'bad'
  const label =
    status === 'online'
      ? `Online${detail?.ai_provider ? ` · ${detail.ai_provider}` : ''}`
      : status === 'checking'
        ? 'Checking'
        : status === 'degraded'
          ? 'Degraded'
          : 'Offline'

  return (
    <header className="gs-header">
      <div className="gs-header-left">
        <button
          type="button"
          className="gs-btn gs-burger"
          onClick={onOpenNav}
          aria-label="Open navigation"
        >
          <Menu size={15} />
        </button>

        <div className="gs-header-titles">
          <nav className="gs-crumb" aria-label="Breadcrumb">
            <Link to="/dashboard" className="gs-crumb-brand" aria-label="GitShield dashboard">
              <BrandLogo decorative className="gs-header-logo" />
            </Link>
            <ChevronRight size={10} aria-hidden="true" />
            <span>{meta.group}</span>
          </nav>
          <h1 className="gs-header-title">{meta.title}</h1>
        </div>
      </div>

      <div className="gs-header-actions">
        {authenticated ? (
          <>
            <span className="gs-badge gs-badge--muted" title={user?.email || ''}>
              {user?.name || user?.email || 'Account'}
            </span>
            <button
              type="button"
              className="gs-btn gs-btn--quiet gs-btn--sm"
              onClick={handleLogout}
              aria-label="Log out"
            >
              <LogOut size={12} /> Logout
            </button>
          </>
        ) : (
          <Link to="/login" className="gs-btn gs-btn--ghost gs-btn--sm">
            <LogIn size={12} /> Sign in
          </Link>
        )}

        <Link
          to="/connections"
          className="gs-badge"
          data-tone={tone}
          title={meta.hint || 'Workspace status'}
        >
          <span className="gs-status-dot" aria-hidden="true" />
          <span className="gs-status-text">Connections</span>
        </Link>
        <Link
          to="/settings"
          className="gs-badge"
          data-tone={tone}
          title={meta.hint || 'Workspace status'}
        >
          <span className="gs-status-dot" aria-hidden="true" />
          <span className="gs-status-text">{label}</span>
        </Link>
        <button
          type="button"
          className="gs-btn gs-btn--quiet gs-btn--sm"
          onClick={check}
          aria-label="Re-check backend status"
        >
          <RefreshCw size={12} />
        </button>
      </div>
    </header>
  )
}
