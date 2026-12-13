import { Link } from 'react-router-dom'
import BrandLogo from '../../components/BrandLogo.jsx'
import { brand, footer } from '../content/site.js'

/**
 * Marketing footer: brand column, three link columns, and a fine-print bar.
 */
export default function Footer() {
  return (
    <footer className="mkt-footer">
      <div className="mkt-footer-grid">
        <div className="mkt-footer-brand">
          <Link to="/" className="mkt-brand" aria-label={`${brand.name} home`}>
            <BrandLogo variant="symbol" decorative className="mkt-brand-symbol" />
            <span className="mkt-brand-name">{brand.name}</span>
          </Link>
          <p className="mkt-footer-blurb">{footer.blurb}</p>
        </div>

        {footer.columns.map((col) => (
          <div key={col.title} className="mkt-footer-col">
            <h4>{col.title}</h4>
            <ul>
              {col.links.map((link) => (
                <li key={link.label}>
                  {link.to ? <Link to={link.to}>{link.label}</Link> : <a href={link.href}>{link.label}</a>}
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>

      <div className="mkt-fineprint">
        <span>
          © {new Date().getFullYear()} {brand.name}. All rights reserved.
        </span>
        <span>{footer.fineprint}</span>
      </div>
    </footer>
  )
}
