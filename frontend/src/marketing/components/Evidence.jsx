import Mosaic from './Mosaic.jsx'
import { evidence } from '../content/site.js'

/**
 * Evidence section: three statement cards in the reference's quote-grid
 * layout, with generated mosaic tiles between them. No testimonials are
 * invented; every statement describes how the product works.
 */
export default function Evidence() {
  const [first, second, third] = evidence.cards

  return (
    <section className="mkt-section" id="evidence" aria-labelledby="mkt-evidence-title">
      <div className="mkt-section-head">
        <span className="mkt-eyebrow">{evidence.eyebrow}</span>
        <h2 id="mkt-evidence-title" className="mkt-h2">
          {evidence.title}
        </h2>
        <p className="mkt-lead">{evidence.lead}</p>
      </div>

      <div className="mkt-evidence">
        <article className="mkt-quote mkt-reveal">
          <span className="mkt-quote-mark" aria-hidden="true">
            &ldquo;
          </span>
          <p className="mkt-quote-body">{first.body}</p>
          <footer className="mkt-quote-foot">
            <span className="mkt-quote-tag">{first.tag}</span>
            <span className="mkt-quote-title">{first.title}</span>
          </footer>
        </article>

        <Mosaic seed={11} cols={10} rows={9} label="Decorative pattern of green squares" />

        <article className="mkt-quote mkt-reveal" style={{ '--delay': '80ms' }}>
          <span className="mkt-quote-mark" aria-hidden="true">
            &ldquo;
          </span>
          <p className="mkt-quote-body">{second.body}</p>
          <footer className="mkt-quote-foot">
            <span className="mkt-quote-tag">{second.tag}</span>
            <span className="mkt-quote-title">{second.title}</span>
          </footer>
        </article>

        <Mosaic seed={29} cols={10} rows={9} label="Decorative pattern of green squares" />

        <article className="mkt-quote mkt-reveal" style={{ '--delay': '160ms' }}>
          <span className="mkt-quote-mark" aria-hidden="true">
            &ldquo;
          </span>
          <p className="mkt-quote-body">{third.body}</p>
          <footer className="mkt-quote-foot">
            <span className="mkt-quote-tag">{third.tag}</span>
            <span className="mkt-quote-title">{third.title}</span>
          </footer>
        </article>

        <Mosaic seed={53} cols={10} rows={9} label="Decorative pattern of green squares" />
      </div>
    </section>
  )
}
