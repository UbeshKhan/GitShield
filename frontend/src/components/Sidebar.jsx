import { NavLink, Link, useNavigate } from 'react-router-dom'
import {
  LayoutDashboard,
  SearchCode,
  Bug,
  FileText,
  ScrollText,
  Settings,
  House,
  Lock,
  LogIn,
  LogOut,
} from 'lucide-react'
import { useAuth } from '../auth/AuthContext.jsx'
import BrandLogo from './BrandLogo.jsx'

// Primary navigation. The order follows the product flow: overview, start a
// scan, triage findings, read reports, then the LogGuard feature and settings.
const ITEMS = [
  { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/analysis/new', label: 'Analyze Repository', icon: SearchCode },
  { to: '/findings', label: 'Findings', icon: Bug },
  { to: '/reports', label: 'Reports', icon: FileText },
  { to: '/log-security', label: 'Log Security', icon: ScrollText },
  { to: '/settings', label: 'Settings', icon: Settings },
]

/**
 * Left navigation. `open` drives the mobile drawer (CSS only above 1024px).
 * NavLink marks the active route with aria-current="page"; the styling keys
 * off that attribute, so the active item keeps one green edge marker.
 */
export default function Sidebar({ open = false, onNavigate }) {
  const { authenticated, signOut } = useAuth()
  const navigate = useNavigate()

  async function handleSignOut() {
    await signOut()
    onNavigate?.()
    navigate('/login', { replace: true })
  }

  return (
    <aside className="gs-sidebar" data-open={open ? 'true' : 'false'} aria-label="Main navigation">
      <div className="gs-sidebar-head">
        <Link to="/dashboard" className="gs-brand" onClick={onNavigate}>
          <BrandLogo variant="symbol" decorative className="gs-brand-symbol" />
          <span className="gs-brand-text">
            <span className="gs-brand-name">GitShield</span>
            <span className="gs-brand-sub">Security platform</span>
          </span>
        </Link>
      </div>

      <nav className="gs-nav" aria-label="Workspace">
        <p className="gs-nav-label">Workspace</p>
        {ITEMS.map(({ to, label, icon: Icon }) => (
          <NavLink key={to} to={to} onClick={onNavigate} className="gs-nav-link">
            <Icon size={14} strokeWidth={1.7} aria-hidden="true" />
            {label}
          </NavLink>
        ))}
      </nav>

      <div className="gs-sidebar-foot">
        <NavLink to="/" end onClick={onNavigate} className="gs-nav-link">
          <House size={14} strokeWidth={1.7} aria-hidden="true" />
          Main site
        </NavLink>
        {authenticated ? (
          <button type="button" className="gs-nav-link gs-nav-button" onClick={handleSignOut}>
            <LogOut size={14} strokeWidth={1.7} aria-hidden="true" />
            Sign out
          </button>
        ) : (
          <NavLink to="/login" onClick={onNavigate} className="gs-nav-link">
            <LogIn size={14} strokeWidth={1.7} aria-hidden="true" />
            Sign in
          </NavLink>
        )}
        <p className="gs-sidebar-note">
          <Lock size={10} aria-hidden="true" style={{ flex: 'none', marginTop: 2 }} />
          Read-only access. Credentials stay on the server.
        </p>
      </div>
    </aside>
  )
}
