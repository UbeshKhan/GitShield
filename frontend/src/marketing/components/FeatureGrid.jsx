import { Lock, ShieldCheck, Grid3x3 } from 'lucide-react'
import AsciiBackdrop from './AsciiBackdrop.jsx'
import { security } from '../content/site.js'

const ART = {
  lock: Lock,
  shield: ShieldCheck,
  grid: Grid3x3,
}

/**
 * Three numbered columns, divided by hairlines, each with a glow panel.
 * Content is the real repository-analysis surface of the product.
 */
export default function FeatureGrid() {
  return (
    <section className="mkt-section" id="security" aria-labelledby="mkt-security-title">
      <div className="mkt-section-head">
        <span className="mkt-eyebrow">{security.eyebrow}</span>
        <h2 id="mkt-security-title" className="mkt-h2">
          {security.title}
        </h2>
        <p className="mkt-lead">{security.lead}</p>
      </div>

      <div className="mkt-features">
        {security.items.map((item, index) => {
          const Icon = ART[item.art] || ShieldCheck
          return (
            <article
              key={item.num}
              className="mkt-feature mkt-reveal"
              style={{ '--delay': `${index * 90}ms` }}
            >
              <header className="mkt-feature-head">
                <span className="mkt-feature-num">{item.num}</span>
                <span>{item.label}</span>
              </header>

              <div className="mkt-art">
                <AsciiBackdrop animated={false} dim />
                <span className="mkt-art-icon" aria-hidden="true">
                  <Icon size={64} strokeWidth={0.9} />
                </span>
              </div>

              <h3 className="mkt-h3">{item.title}</h3>
              <p className="mkt-body">{item.body}</p>
            </article>
          )
        })}
      </div>
    </section>
  )
}
