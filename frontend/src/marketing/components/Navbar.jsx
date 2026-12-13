import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, Menu, X } from 'lucide-react'
import { navLinks, brand } from '../content/site.js'

/**
 * Marketing navigation. A thin bar with a fixed height, hairline border and
 * mono links, matching the reference template. It is separate from the app
 * Sidebar/Header so no dashboard shell is inherited.
 */
export default function Navbar() {
  const [open, setOpen] = useState(false)
  const [scrolled, setScrolled] = useState(false)

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 4)
    onScroll()
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])

  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return undefined
    const mq = window.matchMedia('(min-width: 960px)')
    const onChange = (event) => event.matches && setOpen(false)
    mq.addEventListener('change', onChange)
    return () => mq.removeEventListener('change', onChange)
  }, [])

  return (
    <header className="mkt-nav" data-scrolled={scrolled ? 'true' : 'false'}>
      <div className="mkt-nav-inner">
        <Link to="/" className="mkt-brand" aria-label={`${brand.name} home`}>
          <span className="mkt-brand-mark" aria-hidden="true" />
          <span className="mkt-brand-name">{brand.name}</span>
        </Link>

        <nav className="mkt-links" aria-label="Marketing sections">
          {navLinks.map((link) => (
            <a key={link.href} className="mkt-link" href={link.href}>
              {link.label}
            </a>
          ))}
        </nav>

        <div className="mkt-nav-actions">
          <Link to="/login" className="mkt-btn mkt-btn--ghost mkt-btn--sm mkt-signin">
            Sign in
          </Link>
          <Link to="/dashboard" className="mkt-btn mkt-btn--outline mkt-btn--sm">
            Launch app
          </Link>
          <button
            type="button"
            className="mkt-burger"
            aria-expanded={open}
            aria-controls="mkt-mobile-menu"
            aria-label={open ? 'Close menu' : 'Open menu'}
            onClick={() => setOpen((value) => !value)}
          >
            {open ? <X size={18} /> : <Menu size={18} />}
          </button>
        </div>
      </div>

      <div id="mkt-mobile-menu" className="mkt-mobile" data-open={open ? 'true' : 'false'}>
        <nav className="mkt-mobile-links" aria-label="Marketing sections, mobile">
          {navLinks.map((link) => (
            <a key={link.href} href={link.href} onClick={() => setOpen(false)}>
              {link.label}
            </a>
          ))}
        </nav>
        <div className="mkt-mobile-actions">
          <Link to="/login" className="mkt-btn mkt-btn--ghost" onClick={() => setOpen(false)}>
            Sign in
          </Link>
          <Link to="/dashboard" className="mkt-btn mkt-btn--outline" onClick={() => setOpen(false)}>
            Launch app
          </Link>
          <Link
            to="/analysis/new"
            className="mkt-btn mkt-btn--primary"
            onClick={() => setOpen(false)}
          >
            Start scanning <ArrowRight size={15} />
          </Link>
        </div>
      </div>
    </header>
  )
}
