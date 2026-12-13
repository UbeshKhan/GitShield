import { Link } from 'react-router-dom'
import { ArrowRight, ScanSearch, ScrollText, FileText } from 'lucide-react'
import { coverage } from '../content/site.js'

const ICONS = {
  scan: ScanSearch,
  logs: ScrollText,
  report: FileText,
}

/**
 * Three full-height columns in the reference's plan-card style. There are no
 * prices on purpose: GitShield pricing is not defined, so the cards describe
 * the three real surfaces of the platform instead.
 */
export default function Coverage() {
  return (
    <section className="mkt-section" id="coverage" aria-labelledby="mkt-coverage-title">
      <div className="mkt-section-head">
        <span className="mkt-eyebrow">{coverage.eyebrow}</span>
        <h2 id="mkt-coverage-title" className="mkt-h2">
          {coverage.title}
        </h2>
        <p className="mkt-lead">{coverage.lead}</p>
      </div>

      <div className="mkt-plans">
        {coverage.plans.map((plan, index) => {
          const Icon = ICONS[plan.icon] || ScanSearch
          return (
            <article
              key={plan.name}
              className="mkt-plan mkt-reveal"
              data-featured={plan.featured ? 'true' : 'false'}
              style={{ '--delay': `${index * 80}ms` }}
            >
              <header className="mkt-plan-head">
                <span className="mkt-plan-icon" aria-hidden="true">
                  <Icon size={15} strokeWidth={1.8} />
                </span>
                <span className="mkt-plan-name">{plan.name}</span>
                {plan.featured ? <span className="mkt-plan-tag">{plan.tag}</span> : null}
              </header>

              <p className="mkt-plan-desc">{plan.description}</p>
              <p className="mkt-plan-title">{plan.title}</p>

              <ul className="mkt-plan-list">
                {plan.items.map((item) => (
                  <li key={item}>
                    <span className="mkt-dot" aria-hidden="true" />
                    {item}
                  </li>
                ))}
              </ul>

              <Link
                to={plan.cta.to}
                className={
                  plan.featured
                    ? 'mkt-btn mkt-btn--primary mkt-btn--block'
                    : 'mkt-btn mkt-btn--solid mkt-btn--block'
                }
              >
                {plan.cta.label} <ArrowRight size={14} />
              </Link>
              <span className="mkt-plan-foot">Read-only access</span>
            </article>
          )
        })}
      </div>
    </section>
  )
}
