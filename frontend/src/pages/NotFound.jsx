import { Link } from 'react-router-dom'
import { ArrowRight } from 'lucide-react'

/**
 * 404 page. Rendered inside the marketing shell, so a wrong URL still has
 * navigation and a clear way back to the product.
 */
export default function NotFound() {
  return (
    <div className="mkt-404">
      <span className="mkt-eyebrow">Page not found</span>
      <span className="mkt-404-code">404</span>
      <h1 className="mkt-h2">This page does not exist.</h1>
      <p className="mkt-lead" style={{ maxWidth: '46ch' }}>
        The address may be mistyped, or the page may have moved. Go back to the
        homepage, or open the dashboard.
      </p>
      <div className="mkt-cta-row" style={{ marginTop: 6 }}>
        <Link to="/" className="mkt-btn mkt-btn--primary">
          Back to homepage
        </Link>
        <Link to="/dashboard" className="mkt-btn mkt-btn--ghost">
          Open dashboard <ArrowRight size={16} />
        </Link>
      </div>
    </div>
  )
}
