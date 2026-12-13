import { useEffect, useState } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import Sidebar from './Sidebar.jsx'
import Header from './Header.jsx'

/**
 * Application shell: sidebar on the left, header and routed page on the right.
 *
 * Below 1024px the sidebar becomes a drawer. The burger in the header opens it,
 * and any route change or a click on the backdrop closes it again.
 */
export default function Layout() {
  const [navOpen, setNavOpen] = useState(false)
  const location = useLocation()

  useEffect(() => {
    setNavOpen(false)
  }, [location.pathname])

  useEffect(() => {
    if (!navOpen) return
    function onKey(event) {
      if (event.key === 'Escape') setNavOpen(false)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [navOpen])

  return (
    <div className="gs-app">
      <div className="gs-shell">
        <Sidebar open={navOpen} onNavigate={() => setNavOpen(false)} />

        {navOpen && (
          <button
            type="button"
            className="gs-drawer-scrim"
            aria-label="Close navigation"
            onClick={() => setNavOpen(false)}
          />
        )}

        <div className="gs-main">
          <Header onOpenNav={() => setNavOpen(true)} />
          <main className="gs-content" id="main-content">
            <Outlet />
          </main>
        </div>
      </div>
    </div>
  )
}
