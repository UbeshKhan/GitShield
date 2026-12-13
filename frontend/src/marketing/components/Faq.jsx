import { Plus } from 'lucide-react'
import { faq } from '../content/site.js'

/**
 * FAQ as native <details> elements: it opens and closes without JavaScript,
 * and keeps keyboard and screen-reader behaviour for free.
 */
export default function Faq() {
  return (
    <section className="mkt-section mkt-section--faq" id="faq" aria-labelledby="mkt-faq-title">
      <div className="mkt-section-head">
        <span className="mkt-eyebrow">{faq.eyebrow}</span>
        <h2 id="mkt-faq-title" className="mkt-h2">
          {faq.title}
        </h2>
      </div>

      <div className="mkt-faq">
        {faq.items.map((item, index) => (
          <details className="mkt-faq-item" key={item.q} name="gitshield-faq">
            <summary className="mkt-faq-q">
              <span className="mkt-faq-num">{String(index + 1).padStart(2, '0')}</span>
              <span className="mkt-faq-text">{item.q}</span>
              <span className="mkt-faq-icon" aria-hidden="true">
                <Plus size={13} strokeWidth={2.4} />
              </span>
            </summary>
            <p className="mkt-faq-a">{item.a}</p>
          </details>
        ))}
      </div>
    </section>
  )
}
