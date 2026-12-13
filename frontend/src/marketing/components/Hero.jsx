import { Link } from 'react-router-dom'
import { ArrowRight, GitBranch, ScanSearch, ScrollText, FileText } from 'lucide-react'
import AsciiBackdrop from './AsciiBackdrop.jsx'
import { capabilities, hero } from '../content/site.js'

const ICONS = {
  repo: GitBranch,
  scan: ScanSearch,
  logs: ScrollText,
  report: FileText,
}

/**
 * Hero: a centred headline on a field of drifting digits, two calls to
 * action, then a strip of the four real capabilities of the platform.
 */
export default function Hero() {
  return (
    <>
      <section className="mkt-hero" aria-labelledby="mkt-hero-title">
        <AsciiBackdrop className="mkt-hero-ascii" />
        <div className="mkt-hero-grid" aria-hidden="true" />

        <div className="mkt-hero-inner">
          <span className="mkt-badge">{hero.badge}</span>

          <h1 id="mkt-hero-title" className="mkt-h1">
            {hero.headline.map((line, index) => (
              <span key={line} style={{ '--line': index }}>
                {index > 0 ? ' ' : null}
                {line}
              </span>
            ))}
          </h1>

          <p className="mkt-hero-lead">{hero.lead}</p>

          <div className="mkt-hero-actions">
            <Link to={hero.primaryCta.to} className="mkt-btn mkt-btn--primary mkt-btn--lg">
              {hero.primaryCta.label} <ArrowRight size={15} />
            </Link>
            <Link to={hero.secondaryCta.to} className="mkt-btn mkt-btn--solid mkt-btn--lg">
              {hero.secondaryCta.label}
            </Link>
          </div>

          <p className="mkt-hero-note">{hero.note}</p>
        </div>
      </section>

      <div className="mkt-strip">
        {capabilities.map((item) => {
          const Icon = ICONS[item.icon] || GitBranch
          return (
            <div key={item.label} className="mkt-strip-cell">
              <Icon size={16} strokeWidth={1.6} aria-hidden="true" />
              <div>
                <span className="mkt-strip-label">{item.label}</span>
                <span className="mkt-strip-meta">{item.meta}</span>
              </div>
            </div>
          )
        })}
      </div>
    </>
  )
}
