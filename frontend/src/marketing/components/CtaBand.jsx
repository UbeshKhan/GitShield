import { Link } from 'react-router-dom'
import { ArrowRight } from 'lucide-react'
import Mosaic from './Mosaic.jsx'
import { cta } from '../content/site.js'

export default function CtaBand() {
  return (
    <section className="mkt-cta" aria-labelledby="mkt-cta-title">
      <div className="mkt-cta-art" aria-hidden="true">
        <Mosaic seed={5} cols={7} rows={7} />
        <Mosaic seed={41} cols={7} rows={7} />
      </div>

      <div className="mkt-cta-inner">
        <span className="mkt-eyebrow">Get started</span>
        <h2 id="mkt-cta-title" className="mkt-h2">
          {cta.title}
        </h2>
        <p className="mkt-lead">{cta.body}</p>
        <div className="mkt-cta-actions">
          <Link to={cta.primary.to} className="mkt-btn mkt-btn--primary mkt-btn--lg">
            {cta.primary.label} <ArrowRight size={15} />
          </Link>
          <Link to={cta.secondary.to} className="mkt-btn mkt-btn--outline mkt-btn--lg">
            {cta.secondary.label}
          </Link>
        </div>
      </div>
    </section>
  )
}
