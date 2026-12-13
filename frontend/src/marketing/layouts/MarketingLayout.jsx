import { useEffect, useLayoutEffect, useRef } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import Navbar from '../components/Navbar.jsx'
import Footer from '../components/Footer.jsx'
import '../marketing.css'

/**
 * Public marketing shell: navigation, page content, footer.
 *
 * It deliberately does NOT reuse the dashboard Layout, so marketing pages
 * never inherit the sidebar or the backend status header. All styling lives
 * under the `.mkt` class (see marketing.css) and cannot affect the app theme.
 */
export default function MarketingLayout() {
  const rootRef = useRef(null)
  const { pathname } = useLocation()

  useEffect(() => {
    // jsdom does not implement scrollTo, so a failure here must not break a render.
    try {
      window.scrollTo({ top: 0, behavior: 'auto' })
    } catch {
      /* no scrolling in this environment */
    }
  }, [pathname])

  // Reveal-on-scroll for elements marked .mkt-reveal. A plain
  // IntersectionObserver is enough, so no animation library is needed.
  //
  // The hidden start state is switched on in JS, not in CSS, so content stays
  // readable when JS or IntersectionObserver is missing.
  useLayoutEffect(() => {
    const root = rootRef.current
    if (!root) return undefined
    root.setAttribute('data-reveal', 'on')
    return () => root.removeAttribute('data-reveal')
  }, [])

  useEffect(() => {
    const root = rootRef.current
    if (!root) return undefined
    const nodes = Array.from(root.querySelectorAll('.mkt-reveal'))

    if (typeof IntersectionObserver === 'undefined') {
      nodes.forEach((node) => node.setAttribute('data-visible', 'true'))
      return undefined
    }

    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.setAttribute('data-visible', 'true')
            observer.unobserve(entry.target)
          }
        })
      },
      { rootMargin: '0px 0px -6% 0px', threshold: 0.05 },
    )

    nodes.forEach((node) => {
      if (!node.hasAttribute('data-visible')) observer.observe(node)
    })

    return () => observer.disconnect()
  }, [pathname])

  return (
    <div className="mkt" ref={rootRef}>
      <Navbar />
      <main id="main-content">
        <div className="mkt-frame">
          <Outlet />
        </div>
      </main>
      <div className="mkt-frame">
        <Footer />
      </div>
    </div>
  )
}
